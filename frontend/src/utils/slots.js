/**
 * Builds rolling 30-minute delivery waves starting from the current local time
 * through the next 24 hours (48 waves), plus "Express Now (~20m)" first.
 * Keeps any existing saved slot visible if not on a half-hour boundary.
 */
export function getRolling24hSlots(extraSlot = null) {
  const slots = [{ value: "Express Now (~20m)", label: "Express Now (~20m)" }];
  const now = new Date();
  const base = new Date(now.getTime());
  base.setSeconds(0, 0);
  const mins = base.getMinutes();
  const addMins = mins < 30 ? 30 - mins : 60 - mins;
  base.setMinutes(mins + addMins);

  const todayDate = now.getDate();
  for (let i = 0; i < 48; i += 1) {
    const dt = new Date(base.getTime() + i * 30 * 60 * 1000);
    const h24 = dt.getHours();
    const m = dt.getMinutes();
    const mer = h24 < 12 ? "AM" : "PM";
    const h12 = h24 % 12 || 12;
    const val = `${h12}:${String(m).padStart(2, "0")} ${mer}`;
    const isTomorrow = dt.getDate() !== todayDate;
    slots.push({
      value: val,
      label: isTomorrow ? `${val} (Tomorrow)` : val,
    });
  }

  if (extraSlot && extraSlot !== "N/A" && !slots.some((s) => s.value === extraSlot)) {
    slots.splice(1, 0, { value: extraSlot, label: extraSlot });
  }
  return slots;
}
