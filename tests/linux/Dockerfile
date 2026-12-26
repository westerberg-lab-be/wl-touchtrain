# Everything the tests need but KiCad and cadquery. run.sh builds it on camera/linux's image, which has the camera program's tools.
FROM wl-kiosk-camera-test
RUN dnf -y -q install make findutils python3-pip ngspice arm-none-eabi-gcc-cs arm-none-eabi-gcc-cs-c++ arm-none-eabi-newlib
RUN python3 -m pip install -q --root-user-action ignore --break-system-packages "adafruit-circuitpython-pioasm>=1.3"
RUN git -c advice.detachedHead=false clone -q --depth 1 -b 2.3.1 https://github.com/raspberrypi/pico-sdk /pico-sdk && \
    git -C /pico-sdk submodule -q update --init --depth 1 lib/tinyusb
# Two tests compare copies here with where they came from. Of wl-sync only the commit that was copied: a change there must not fail this.
RUN git clone -q --no-checkout https://github.com/westerberg-lab-be/wl-pcbr /lab/wl-pcbr && \
    git clone -q --no-checkout https://github.com/westerberg-lab-be/wl-sync /lab/wl-sync && git -C /lab/wl-sync update-ref -d refs/remotes/origin/main
ENV PICO_SDK_PATH=/pico-sdk PYTHONDONTWRITEBYTECODE=1 KIOSK_CAMERA_BUILD=/build/camera
