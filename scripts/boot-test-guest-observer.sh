#!/bin/bash
set -u
export SYSTEMD_PAGER=cat PAGER=cat
finish() {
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
    for path in /usr/local/sbin/pib-first-boot /etc/NetworkManager/dispatcher.d/99-pib-update-ip; do
      [[ -x "$path" ]] || finish RENAMED_PATH_MISSING
    done
    [[ -d /opt/pib-image && -d /usr/local/lib/pib-image ]] || finish RENAMED_PATH_MISSING
    [[ -d /dev/bus/usb ]] || finish USB_MISSING
    echo PIB_BOOT_USB=AVAILABLE
    [[ "$(systemctl show pib-first-boot.service -p FragmentPath --value)" == /etc/systemd/system/pib-first-boot.service ]] || finish RENAMED_UNIT_MISSING
    [[ "$(systemctl show pib-first-boot.service -p ExecStart --value)" == *"/usr/local/sbin/pib-first-boot"* ]] || finish RENAMED_UNIT_MISSING
    for old in /opt/pib-e2 /usr/local/lib/pib-e2 /usr/local/sbin/pib-e2-first-boot /etc/systemd/system/pib-e2-first-boot.service; do
      [[ ! -e "$old" && ! -L "$old" ]] || finish OLD_PATH_PRESENT
    done
    substate="$(systemctl show pib-first-boot.service -p SubState --value)"
    if [[ "$substate" != exited ]]; then
      sleep 5
      continue
    fi
    [[ "$(systemctl show pib-first-boot.service -p ExecMainStatus --value)" == 0 ]] || finish FIRSTBOOT_FAILED
    code="$(curl -sS --max-time 10 -o /dev/null -w '%{http_code}' http://127.0.0.1/)" || finish CEREBRA_HTTP_FAILED
    [[ "$code" == 200 ]] || finish CEREBRA_HTTP_FAILED
    [[ -n "$(docker ps -q)" ]] || finish CONTAINERS_MISSING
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
