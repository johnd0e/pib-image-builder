#!/usr/bin/env python3
import fcntl, hashlib, json, os, platform, resource, shutil, signal, subprocess, sys, time
from pathlib import Path
from pib_download_cache import Cache

stage=Path(os.environ["PIB_TEST_STAGE"]).resolve()
assert stage.name.startswith("pib-decoded-test-") and stage.parent==Path("/var/tmp")
work=stage/"work"
source=Path("/home/pib/e2-stage/runs/20261224T194821Z-v0.7.24-412643")
archive=source/"inputs/base-os.img.xz"
meta=json.loads((source/"base-os.json").read_text())
raw_sha=meta["image_sha256_verified"]
raw_size=meta["image_size_bytes"]
archive_sha=meta["download_sha256_verified"]
assert raw_sha=="fd98e948713b5484e6a2d42bdffd994af2ddffabff0c0af6178d0792328f9278"
assert raw_size==5821693952
def digest(p):
 h=hashlib.sha256()
 with p.open("rb") as f:
  for b in iter(lambda:f.read(1024*1024),b""): h.update(b)
 return h.hexdigest()
def io():
 return {k:int(v) for line in Path("/proc/self/io").read_text().splitlines() for k,v in [line.split(":")]}
def cpu():
 a=resource.getrusage(resource.RUSAGE_SELF); b=resource.getrusage(resource.RUSAGE_CHILDREN)
 return a.ru_utime+a.ru_stime+b.ru_utime+b.ru_stime
def advise(p):
 if hasattr(os,"posix_fadvise"):
  with p.open("rb") as f: os.posix_fadvise(f.fileno(),0,0,os.POSIX_FADV_DONTNEED)
def sync(p):
 with p.open("rb") as f: os.fsync(f.fileno())
def allocated(p):
 return p.stat().st_blocks*512 if p.exists() else 0
def stop(signum,frame):
 raise TimeoutError("test interrupted")
signal.signal(signal.SIGTERM,stop)
assert platform.machine()=="aarch64"
root=subprocess.check_output(["findmnt","-nro","SOURCE","/"],text=True).strip()
assert root=="/dev/nvme0n1p2"
assert subprocess.check_output(["findmnt","-nro","SOURCE","--target",str(stage)],text=True).strip()==root
assert shutil.disk_usage(stage).free>=128*1024**3
lockpath=Path("/run/lock/pib-image-build.lock")
if not lockpath.exists(): lockpath=Path("/run/lock/pib-build-e2-image.lock")
results=[]
with lockpath.open("rb") as lock:
 fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
 work.mkdir(mode=0o700)
 try:
  local=work/"source.xz"
  shutil.copyfile(archive,local)
  sync(local)
  assert digest(local)==archive_sha
  cache=Cache(work/"cache")
  output=work/"run.img"
  cached=cache.decoded_directory()/ (raw_sha+".img")
  print("TEST_READY",json.dumps(dict(arch=platform.machine(),root=root,raw_bytes=raw_size,archive_bytes=local.stat().st_size,free=shutil.disk_usage(stage).free)),flush=True)
  def trial(kind):
   assert not output.exists()
   assert shutil.disk_usage(stage).free>=110*1024**3
   advise(local if kind=="baseline" or kind=="cold" else cached)
   before=io(); c=cpu(); t=time.monotonic()
   if kind=="baseline":
    with output.open("xb") as f:
     subprocess.run(["xz","-T0","-dc","--",str(local)],stdout=f,check=True)
     f.flush(); os.fsync(f.fileno())
    assert output.stat().st_size==raw_size and digest(output)==raw_sha
   else:
    cache.materialize_decoded(local,raw_sha,raw_size,output)
    sync(output)
   elapsed=time.monotonic()-t; cp=cpu()-c; after=io()
   # The cache helper has verified the output before publication.
   assert output.stat().st_size==raw_size
   record=dict(kind=kind,seconds=round(elapsed,3),cpu_seconds=round(cp,3),
               read_bytes=after["read_bytes"]-before["read_bytes"],
               write_bytes=after["write_bytes"]-before["write_bytes"],
               output_allocated=allocated(output),cache_allocated=allocated(cached),
               free_bytes=shutil.disk_usage(stage).free)
   results.append(record); print("TRIAL",json.dumps(record,sort_keys=True),flush=True)
   output.unlink()
  trial("cold")
  for kind in ("baseline","warm","warm","baseline","baseline","warm"): trial(kind)
  assert digest(cached)==raw_sha
  print("DECODED_TEST_PASS",flush=True)
 finally:
  (stage/"results.json").write_text(json.dumps(results,indent=2)+"\n")
  shutil.rmtree(work)
  print("PRIVATE_WORK_CLEANED",not work.exists(),flush=True)
