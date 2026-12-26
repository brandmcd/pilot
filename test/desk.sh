#!/bin/bash
# Private invisible GNOME desktop for tests: own D-Bus and runtime dir, shared PipeWire.
R=/tmp/pilot-t/run; rm -rf $R; mkdir -p -m700 $R /tmp/pilot-t/conf
export XDG_RUNTIME_DIR=$R PIPEWIRE_RUNTIME_DIR=/run/user/1000 PULSE_SERVER=unix:/run/user/1000/pulse/native XDG_CONFIG_HOME=/tmp/pilot-t/conf XDG_DATA_HOME=/tmp/pilot-t/conf/data GSETTINGS_BACKEND=memory
unset DISPLAY WAYLAND_DISPLAY DBUS_SESSION_BUS_ADDRESS
exec dbus-run-session -- bash -c 'echo "export DBUS_SESSION_BUS_ADDRESS=$DBUS_SESSION_BUS_ADDRESS XDG_RUNTIME_DIR=$XDG_RUNTIME_DIR PIPEWIRE_RUNTIME_DIR=$PIPEWIRE_RUNTIME_DIR XDG_CONFIG_HOME=$XDG_CONFIG_HOME XDG_DATA_HOME=$XDG_DATA_HOME GSETTINGS_BACKEND=memory WAYLAND_DISPLAY=wayland-t" > /tmp/pilot-t/env; exec gnome-shell --headless --virtual-monitor 1920x1200 --wayland-display wayland-t'
