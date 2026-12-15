# Bash helpers for isolated Xvfb displays used by the 1C screenshot drivers.
# Do not wait for a motion event when the pointer is already at its target.
ui_move() {
  local x="$1" y="$2" pos
  [[ "$x" =~ ^[0-9]+$ && "$y" =~ ^[0-9]+$ ]] || return 2
  pos="$(timeout 4 xdotool mousemove "$x" "$y" getmouselocation --shell)" || return 1
  if [[ $'\n'$pos$'\n' != *$'\n'"X=$x"$'\n'* || $'\n'$pos$'\n' != *$'\n'"Y=$y"$'\n'* ]]; then
    echo "Курсор не в точке ($x,$y), действие отменено" >&2
    return 1
  fi
}

ui_click() {
  ui_move "$1" "$2" && timeout 4 xdotool click 1
}

ui_wheel() {
  local button="$1" count="$2" delay="${UI_WHEEL_DELAY_MS:-45}"
  [[ "$button" =~ ^[45]$ && "$count" =~ ^[0-9]{1,3}$ && "$delay" =~ ^[0-9]{1,3}$ ]] || return 2
  (( 10#$count > 0 )) || return 0
  timeout "$((5 + 10#$count * (10#$delay + 150) / 1000))" \
    xdotool click --repeat "$count" --delay "$delay" "$button"
}

# One session, one pass. Each line is a scroll or a click with reference PNGs.
# No eval/source of the plan. Refuse to click on a different screen.
ui_plan() {
  local plan="$1" out="$2" width="$3" height="$4" refs
  local op a b before after extra alternate step=0 prefix frame attempt
  refs="$(dirname "$plan")"
  while read -r op a b before after extra || [[ -n "$op" ]]; do
    [[ -z "$op" || "$op" == \#* ]] && continue
    step=$((step+1))
    prefix="$out/step-$step"
    if [[ -n "$extra" || ! "$a" =~ ^[0-9]+$ || ! "$b" =~ ^[0-9]+$ ||
          ! "$before" =~ ^([-._a-zA-Z0-9]+\.png([+][-._a-zA-Z0-9]+\.png)?|-)$ ||
          ! "$after" =~ ^([-._a-zA-Z0-9]+\.png|-)$ ]]; then
      echo "Ошибка строки плана на шаге $step" >&2
      return 2
    fi
    if [[ "$after" != - && ! -s "$refs/$after" ]]; then
      echo "Нет эталона $refs/$after" >&2
      return 2
    fi
    echo "$(date -u +%T) step=$step $op $a $b"
    if [[ "$before" != - ]]; then
      # Only explicitly reviewed alternatives. Never mask or ignore pixels.
      alternate="${before##*+}"
      before="${before%%+*}"
      if [[ ! -s "$refs/$before" || ! -s "$refs/$alternate" ]]; then
        echo "Нет эталона до действия на шаге $step" >&2
        return 2
      fi
      scrot -o "$prefix-before.png" || return 1
      if cmp -s "$refs/$before" "$prefix-before.png"; then
        echo "Эталон $before"
      elif [[ "$before" != "$alternate" ]] && cmp -s "$refs/$alternate" "$prefix-before.png"; then
        echo "Эталон $alternate"
      else
        echo "Шаг $step остановлен до действия. Сверь $prefix-before.png и $refs/$before" >&2
        return 1
      fi
    fi
    case "$op" in
      wheel)
        ui_move "$((width/2))" "$((height/2))" || return 1
        ui_wheel "$a" "$b" || return 1 ;;
      click)
        if [[ "$before" == - || "$after" == - ]]; then
          echo "Для клика нужны эталоны до и после" >&2
          return 2
        fi
        if cmp -s "$refs/$before" "$refs/$after" || cmp -s "$refs/$alternate" "$refs/$after"; then
          echo "Клик требует различимых состояний до и после" >&2
          return 2
        fi
        ui_click "$a" "$b" || return 1 ;;
      *) echo "Неизвестное действие $op" >&2; return 2 ;;
    esac
    frame="$prefix.png"
    for attempt in 1 2 3 4 5; do
      if [[ "$after" == - ]]; then sleep 1; else sleep 0.35; fi
      scrot -o "$frame" || return 1
      if [[ "$after" == - ]] || cmp -s "$refs/$after" "$frame"; then break; fi
      if [[ "$attempt" == 5 ]]; then
        echo "Шаг $step остановлен после действия. Сверь $frame и $refs/$after" >&2
        return 1
      fi
    done
    echo "$(date -u +%T) SHOT $frame"
  done < "$plan"
  ((step > 0))
}
