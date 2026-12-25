#!/bin/bash
set -u
export SYSTEMD_PAGER=cat PAGER=cat
finish() {
  # Forward only metric records; the host retains them in its private report.
  echo PIB_BOOT_PRIVATE_LOG_BEGIN
  if [[ -r /opt/pib-image/oci/oci-manifest.tsv ]]; then
    awk -F '\t' 'NF == 4 { print "PIB_BOOT_PRIVATE_LINE PIB_BOOT_EXPECTED_IMAGE " $1 }' /opt/pib-image/oci/oci-manifest.tsv
  fi
  if [[ -r /var/log/pib-firstboot-metrics.log ]]; then
    awk '/^PIB_FIRSTBOOT_METRIC_V1 / { print "PIB_BOOT_PRIVATE_LINE " $0 }' /var/log/pib-firstboot-metrics.log
  fi
  echo PIB_BOOT_PRIVATE_LOG_END
  echo "PIB_BOOT_TEST=$1"
  systemctl poweroff --no-block || true
  exit "${2:-1}"
}
capture_failure() {
  echo PIB_BOOT_PRIVATE_LOG_BEGIN
  tail -n 120 /var/log/pib-firstboot.log 2>/dev/null | awk '{ print "PIB_BOOT_PRIVATE_LINE " $0 }' || true
  if [[ -s /var/lib/pib-image/firstboot-failed ]]; then
    awk '{ print "PIB_BOOT_PRIVATE_LINE " $0 }' /var/lib/pib-image/firstboot-failed
  fi
  echo PIB_BOOT_PRIVATE_LOG_END
}
last_failure=
echo PIB_BOOT_TEST=OBSERVER_STARTED
for ((elapsed=0; elapsed<@SECONDS@; elapsed+=5)); do
  if [[ -s /var/lib/pib-image/firstboot-complete ]]; then
    [[ -d /dev/bus/usb ]] || finish USB_MISSING
    echo PIB_BOOT_USB=AVAILABLE
    substate="$(systemctl show pib-first-boot.service -p SubState --value)"
    if [[ "$substate" != exited ]]; then
      sleep 5
      continue
    fi
    [[ "$(systemctl show pib-first-boot.service -p ExecMainStatus --value)" == 0 ]] || finish FIRSTBOOT_FAILED
    code="$(curl -sS --max-time 10 -o /dev/null -w '%{http_code}' http://127.0.0.1/)" || finish CEREBRA_HTTP_FAILED
    [[ "$code" == 200 ]] || finish CEREBRA_HTTP_FAILED
    containers="$(docker ps -q)" || finish DOCKER_FAILED
    [[ -n "$containers" ]] || finish CONTAINERS_MISSING
    docker ps --format 'CONTAINER {{.Names}} {{.Status}}' || finish DOCKER_FAILED
    echo PIB_BOOT_CHECK=CEREBRA_HTTP_OK
    finish PASS 0
  fi
  if [[ -s /var/lib/pib-image/firstboot-failed ]]; then
    failure="$(cat /var/lib/pib-image/firstboot-failed)"
    if [[ "$failure" != "$last_failure" ]]; then
      capture_failure
      last_failure="$failure"
    fi
  fi
  if systemctl is-failed --quiet pib-first-boot.service; then
    status="$(systemctl show pib-first-boot.service -p ExecMainStatus --value)"
    if [[ "$status" == 78 ]]; then finish FIRSTBOOT_FAILED; fi
  fi
  if (( elapsed % 60 == 0 )); then
    echo "PIB_BOOT_PROGRESS=waiting elapsed_seconds=$elapsed"
  fi
  sleep 5
done
capture_failure
finish TIMEOUT
