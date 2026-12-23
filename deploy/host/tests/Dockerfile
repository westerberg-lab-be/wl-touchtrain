FROM fedora:44
RUN dnf -y -q install systemd systemd-udev kmod mokutil akmods openssl
# The package lists, kept, so a run does not fetch them again. Rebuild the image to see newer ones.
RUN dnf -y -q install https://mirrors.rpmfusion.org/free/fedora/rpmfusion-free-release-44.noarch.rpm \
    https://mirrors.rpmfusion.org/nonfree/fedora/rpmfusion-nonfree-release-44.noarch.rpm && dnf -q makecache
