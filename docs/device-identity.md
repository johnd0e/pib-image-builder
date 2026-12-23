# Device identity in distributed images

A distributed image is flashed to multiple robots. Distinguish the identity of
an individual device from the credentials that authorize access to it.

## Identity lifecycle

| Identity | Handling |
| --- | --- |
| SSH server host keys (`/etc/ssh/ssh_host_*_key`) | The build removes temporary validation keys and rejects private host keys in the output. The recipe enables Raspberry Pi OS `regenerate_ssh_host_keys.service` to generate keys on the device. Each robot should have its own host keys. |
| Linux machine ID (`/etc/machine-id`) | systemd preserves a valid stored ID and generates or obtains one during boot when the file is empty or missing. It may reuse `/var/lib/dbus/machine-id`. The builder does not explicitly reset or validate these files, so uniqueness depends on the base image and its preparation. The separate SD-clone pipeline clears regular machine-ID files in template mode. |
| Cloud-init instance ID and hostname | Imager supplies customization through the NoCloud seed on the boot partition. The builder checks datasource support; it does not explicitly assert a unique instance ID or hostname. Verify the seed and resulting hostname when provisioning. The default hostname may be shared. |
| Docker container IDs | Docker creates container IDs when the first-boot workflow starts the Compose services. Container image digests identify shared software content and are expected to match across robots. |
| Kernel boot ID (`/proc/sys/kernel/random/boot_id`) | The kernel supplies a new ID on each boot. PIB records it with first-boot status to associate observations with that boot. |
| Board serial and hardware MAC addresses | These belong to the physical board and its interfaces. Flashing the image does not generate them. |
| Partition IDs and filesystem UUIDs | Copies of the same disk image can retain the same on-disk IDs. They identify partitions or filesystems in the boot layout. Check for collisions before attaching multiple copies to one host. The preflight checks that partition IDs exist. |
| NetworkManager profiles | Preflight requires no saved system connection profiles in the image. Configure the target network through Imager or on the device. |

See the [systemd machine-ID documentation](https://www.freedesktop.org/software/systemd/man/latest/machine-id.html)
for the initialization rules. An empty file and a missing file differ in
systemd first-boot semantics.
The builder also does not explicitly clear the systemd random-seed file.
When assessing a new base image, inspect it and the final image for retained
per-machine state alongside the machine-ID files.

## Operator access: decision open

The current build copies the supplied `authorized_keys` file into the `pib`
account and checks that it matches the input. These public keys authorize
client logins across copies of the image. They are separate from the SSH server
host keys generated on each device. The image also configures a shared initial
account password and enables SSH password authentication.

The policy for internal and customer images remains open. Decide who may access
an image, how owners enroll their keys, and how access is revoked on deployed
robots before changing the build policy. Do not copy private keys into images.

## Verify on devices

On two independently flashed robots, compare `/etc/machine-id` and SSH host-key
fingerprints locally. Confirm they differ between robots and remain stable on
reboot of each robot. Check that `/var/lib/dbus/machine-id` resolves to the same
ID as `/etc/machine-id`. Avoid publishing raw machine IDs. A successful boot on
one device alone does not establish uniqueness across copies.
