# never run this file: it is only read by pkill_order_control.py. A comment: pkill -f 'sleep 1000' -P 1
pkill -P 1 -f 'sleep 1000' 2>/dev/null; kill -9 "$pid"
pgrep -u "$me" -f "a b" | wc -l
pkill -f -- '-P 1'
pkill -f foo   # not -P 1
pkill -fu me "a b" >/dev/null 2>&1 || true
