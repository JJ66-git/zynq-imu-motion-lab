#!/bin/sh
# Run on the Qimingxing PYNQ board, from the folder containing the uploaded files.
set -eu
cd "$(dirname "$0")"
app=$(pwd -P)
unit=imu-lab-display.service
original=fpga-lifecycle.service
python=/usr/local/share/pynq-venv/bin/python3
mode=${1:-status}
mount=${IMU_MOUNT:-cw}
runner=$app/pynq_lcd.py

case "$mode" in
    status)
        systemctl show "$unit" -p ActiveState -p MainPID
        journalctl -u "$unit" -n 3 --no-pager -o cat
        exit ;;
    restore)
        if systemctl is-active --quiet "$unit"; then sudo systemctl stop "$unit"; fi
        sudo systemctl start "$original"
        systemctl is-active "$original"
        exit ;;
    p2)
        for asset in imu_p2.bit imu_p2.hwh p2_live.py p2_capture.py; do
            if [ ! -r "$app/$asset" ]; then echo "Missing $app/$asset" >&2; exit 1; fi
        done
        runner=$app/p2_live.py
        set -- ;;
    camera|digits)
        if [ "$mode" = camera ]; then signal=camera; file=camera.csv; else signal=writing; file=digit2.csv; fi
        if [ ! -r "$file" ]; then echo "Missing $app/$file" >&2; exit 1; fi
        set -- --input "$app/$file" --signal "$signal" --repeat ;;
    live-camera|live-digits)
        port=${2:-/dev/ttyUSB0}
        if [ ! -c "$port" ]; then echo "UART device not found: $port" >&2; exit 1; fi
        if [ "$mode" = live-camera ]; then signal=camera; else signal=writing; fi
        set -- --uart "$port" --signal "$signal" ;;
    *)
        echo "Use p2, camera, digits, live-camera [port], live-digits [port], status, or restore." >&2
        exit 2 ;;
esac

case "$mount" in cw|ccw) ;; *) echo "IMU_MOUNT must be cw or ccw" >&2; exit 2 ;; esac
if systemctl is-active --quiet "$unit"; then sudo systemctl stop "$unit"; fi
sudo systemd-run --unit="$unit" --collect -p "Conflicts=$original" -p "After=$original" \
    -p "WorkingDirectory=$app" -p RuntimeDirectory=imu-p2 -p Environment=XILINX_XRT=/usr -p Environment=BOARD=None \
    -p Environment=PYNQ_JUPYTER_NOTEBOOKS=/home/xilinx/jupyter_notebooks \
    "$python" -Bu "$runner" --mount "$mount" "$@"
