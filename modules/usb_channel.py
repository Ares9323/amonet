"""Serial-like BROM channel over pyusb bulk endpoints (Linux).

The Kamakiri DA trick sends CDC class control requests to interface 0.
pyusb (and usbfs) must claim the recipient interface for that, which fails
with EBUSY while cdc_acm owns it to provide /dev/ttyACM*. This channel
detaches cdc_acm, claims both CDC interfaces and speaks the BROM byte
protocol over the data interface's bulk endpoints, so the control requests
and the serial frames share one claimed handle.
"""

import time

VID = 0x0E8D
PID_BROM = 0x0003


class UsbBromChannel:
    def __init__(self, timeout=5.0, wait=2.0, device=None):
        import usb.core
        import usb.util

        self._usb = usb
        self.timeout = timeout
        self._claimed = []
        self._detached = []
        self._trace = None
        if device is None:
            deadline = time.time() + wait
            while device is None:
                device = usb.core.find(idVendor=VID, idProduct=PID_BROM)
                if device is None:
                    if time.time() > deadline:
                        raise RuntimeError("BROM USB device 0e8d:0003 not found")
                    time.sleep(0.05)
        self.udev = device
        try:
            self._claim()
            self._buf = bytearray()
            import os
            path = os.environ.get("AMONET_TRACE")
            self._trace = open(path, "a", buffering=1) if path else None
        except Exception:
            # A failed setup must not leave cdc_acm detached or interfaces
            # claimed: the next attempt would see EBUSY.
            self.close()
            raise

    def _claim(self):
        usb = self._usb
        dev = self.udev
        self.ep_in = self.ep_out = None
        for intf in dev.get_active_configuration():
            num = intf.bInterfaceNumber
            if num in self._claimed:
                continue
            try:
                if dev.is_kernel_driver_active(num):
                    dev.detach_kernel_driver(num)
                    self._detached.append(num)
            except (NotImplementedError, usb.core.USBError):
                pass
            usb.util.claim_interface(dev, num)
            self._claimed.append(num)
            for ep in intf:
                if usb.util.endpoint_type(ep.bmAttributes) != usb.util.ENDPOINT_TYPE_BULK:
                    continue
                if usb.util.endpoint_direction(ep.bEndpointAddress) == usb.util.ENDPOINT_IN:
                    self.ep_in = self.ep_in or ep
                else:
                    self.ep_out = self.ep_out or ep
        if self.ep_in is None or self.ep_out is None:
            raise RuntimeError("BROM USB device has no bulk endpoints")

    # pyserial-like surface used by common.Device
    def write(self, data):
        data = bytes(data)
        if self._trace:
            self._trace.write("%.3f W %s\n" % (time.time(), data.hex()))
        sent = 0
        while sent < len(data):
            sent += self.ep_out.write(data[sent:], int(self.timeout * 1000))
        return sent

    def _fill(self, ms):
        try:
            chunk = self.ep_in.read(max(self.ep_in.wMaxPacketSize, 512), ms)
        except self._usb.core.USBTimeoutError:
            return False
        except self._usb.core.USBError as exc:
            if getattr(exc, "errno", None) == 110:
                return False
            raise
        self._buf += bytes(chunk)
        if self._trace:
            self._trace.write("%.3f R %s\n" % (time.time(), bytes(chunk).hex()))
        return True

    def read(self, size=1):
        deadline = time.time() + self.timeout
        while len(self._buf) < size:
            left = deadline - time.time()
            if left <= 0:
                break
            self._fill(max(1, int(left * 1000)))
        out = bytes(self._buf[:size])
        del self._buf[:size]
        return out

    def reset_input_buffer(self):
        self._buf.clear()
        while self._fill(10):
            self._buf.clear()

    flushInput = reset_input_buffer

    def flush(self):
        pass

    def ctrl_transfer(self, request_type, request, value, index, data):
        return self.udev.ctrl_transfer(request_type, request, value, index, data)

    def close(self):
        udev = self.udev
        if udev is None:
            return
        # Release every interface before reattaching: cdc_acm binds both.
        for num in self._claimed:
            try:
                self._usb.util.release_interface(udev, num)
            except Exception:
                pass
        for num in sorted(set(self._claimed) | set(self._detached)):
            try:
                udev.attach_kernel_driver(num)
            except Exception:
                pass
        self._claimed = []
        self._detached = []
        self.udev = None
        if self._trace is not None:
            self._trace.close()
            self._trace = None
        self._usb.util.dispose_resources(udev)
