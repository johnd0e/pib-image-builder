"""Common ARM64 KVM machine options for disposable guests."""


def machine_args(cpus, memory_mib, serial):
    if cpus < 1 or memory_mib < 1024:
        raise ValueError("invalid guest resources")
    return ["qemu-system-aarch64", "-machine", "virt,accel=kvm", "-cpu", "host",
            "-smp", str(cpus), "-m", str(memory_mib), "-display", "none",
            "-monitor", "none", "-serial", f"file:{serial}"]
