#!/usr/bin/env python3
"""Feed malformed broker packets to the real PubSubClient3 parser (run `pio test -e native` first)."""
import os
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
LIB = ROOT / ".pio/libdeps/native/PubSubClient3/src"
with tempfile.TemporaryDirectory() as directory:
    work = Path(directory)
    (work / "Arduino.h").write_text(r"""
#pragma once
#include <cstddef>
#include <cstdint>
#include <cstdlib>
#include <cstring>
#define PROGMEM
#define PGM_P const char *
#define pgm_read_byte_near(p) (*(const uint8_t *)(p))
#define strnlen_P strnlen
#define strlen_P strlen
#define memcpy_P memcpy
class __FlashStringHelper;
inline unsigned long millis() { return 0; }
inline void yield() {}
inline void vTaskDelay(unsigned) {}
inline void delay(unsigned long) {}
struct Print {
    virtual size_t write(uint8_t) = 0;
    virtual size_t write(const uint8_t *, size_t) = 0;
};
""")
    (work / "IPAddress.h").write_text("#pragma once\nstruct IPAddress { IPAddress(int = 0, int = 0, int = 0, int = 0) {} };\n")
    (work / "Stream.h").write_text("""#pragma once
#include "Arduino.h"
struct Stream : Print {};
""")
    (work / "Client.h").write_text("""#pragma once
#include "IPAddress.h"
#include "Stream.h"
struct Client : Stream {
    virtual int connect(IPAddress, uint16_t) = 0;
    virtual int connect(const char *, uint16_t) = 0;
    virtual size_t write(const uint8_t *, size_t) = 0;
    virtual int available() = 0;
    virtual int read() = 0;
    virtual int read(uint8_t *, size_t) = 0;
    virtual void flush() = 0;
    virtual void stop() = 0;
    virtual uint8_t connected() = 0;
};
""")
    (work / "test.cpp").write_text(r"""
#include <cassert>
#include <string>
#include <vector>
#include "PubSubClient.h"
struct Broker : Client {
    std::vector<uint8_t> input;
    size_t pos = 0;
    int connect(IPAddress, uint16_t) override { return 1; }
    int connect(const char *, uint16_t) override { return 1; }
    size_t write(uint8_t) override { return 1; }
    size_t write(const uint8_t *, size_t n) override { return n; }
    int available() override { return input.size() - pos; }
    int read() override { return available() ? input[pos++] : -1; }
    int read(uint8_t *out, size_t n) override {
        size_t i = 0; while (i < n && available()) out[i++] = read(); return i;
    }
    void flush() override {}
    void stop() override {}
    uint8_t connected() override { return 1; }
};
int main() {
    Broker broker;
    broker.input = {0x20, 2, 0, 0};  // CONNACK
    std::string seen;
    PubSubClient mqtt(broker);
    mqtt.setServer("broker", 1883);
    mqtt.setCallback([&](char *topic, uint8_t *payload, size_t n) {
        seen += std::string(topic) + "=" + std::string((char *)payload, n);
    });
    assert(mqtt.connect("test"));
    broker.input.insert(broker.input.end(), {0x30, 4, 0, 1, 'a', 'x'});
    mqtt.loop();
    assert(seen == "a=x");
    // Declared topic length 0xFFFF in a 6-byte packet must not be trusted.
    broker.input.insert(broker.input.end(), {0x30, 4, 0xFF, 0xFF, 'a', 'b'});
    mqtt.loop();
    assert(seen == "a=x");
}
""")
    binary = work / "test"
    subprocess.run(
        [os.environ.get("CXX", "c++"), "-std=gnu++17", "-fsanitize=address,undefined", "-DESP32",
         "-I", str(work), "-I", str(LIB), str(LIB / "PubSubClient.cpp"), str(work / "test.cpp"), "-o", str(binary)],
        check=True,
    )
    subprocess.run([str(binary)], check=True, timeout=30)
print("MQTT packet parser rejects oversized topic lengths")
