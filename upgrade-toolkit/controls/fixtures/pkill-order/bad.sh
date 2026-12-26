# never run this file: it is only read by pkill_order_control.py
pkill -f "$W/fake" 2>/dev/null; pkill -f 'sleep 1000' -P 1 2>/dev/null
if pgrep "some name" -u me; then :; fi
pkill -f foo 2>/dev/null -P 1
