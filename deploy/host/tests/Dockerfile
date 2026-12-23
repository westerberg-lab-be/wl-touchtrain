FROM fedora:44
RUN dnf -y -q install systemd systemd-udev kmod mokutil
# The package lists, kept, so a run does not fetch them again. Rebuild the image to see newer ones.
RUN dnf -q makecache
RUN dnf -y -q install util-linux
