// The monthly total of a 公司背调 report as hourly pay (the money card of ResearchCard.vue). Worked out here and not in
// research.py, so reports written before this existed show it too.

const ASSUMED_HOLIDAYS = 120 // two days a week + public holidays
const ASSUMED_DAY_HOURS = 8 // the legal maximum of a day

/** 所定労働時間 of a day out of the report's 工作时间 text ("实际工作7小时45分", "実働7.5時間", "7.75 hours"), or null.
 * Only 7–8 h counts: the same text also names breaks, weekly limits and overtime. */
export function dayHours(text) {
  for (const m of String(text ?? '').matchAll(/(\d+(?:\.\d+)?)\s*(?:小时|小時|時間|时间|hours?|hrs?|h)(?![a-z])(?:\s*(\d{1,2})\s*(?:分|min|m(?![a-z])))?/gi)) {
    const hours = Number(m[1]) + Number(m[2] ?? 0) / 60
    if (hours >= 7 && hours <= 8) return hours
  }
  return null
}

/** { hourly, hours, overtimeHourly, ... } in yen per hour, or null when the monthly total is unknown.
 * Fixed overtime pay is taken out of the monthly total and gets its own rate; when only its hours are public, the total
 * is spread over the normal and the overtime hours together. */
export function hourlyPay(report) {
  const pay = report?.pay
  if (!pay?.monthly_total) return null
  const overtimePay = pay.fixed_overtime_pay || 0
  const overtimeHours = pay.fixed_overtime_hours || 0
  if (overtimePay >= pay.monthly_total) return null

  const holidays = report.metrics?.annual_holidays || null
  const perDay = dayHours(report.employment?.work_hours)
  const monthHours = ((365 - (holidays ?? ASSUMED_HOLIDAYS)) * (perDay ?? ASSUMED_DAY_HOURS)) / 12
  const mixed = !overtimePay && overtimeHours > 0
  const hours = mixed ? monthHours + overtimeHours : monthHours
  return {
    hourly: (pay.monthly_total - overtimePay) / hours,
    hours,
    monthHours,
    holidays: holidays ?? ASSUMED_HOLIDAYS,
    holidaysAssumed: holidays == null,
    perDay: perDay ?? ASSUMED_DAY_HOURS,
    perDayAssumed: perDay == null,
    overtimePay,
    overtimeHours,
    mixed,
    hasOvertime: overtimePay > 0 || overtimeHours > 0,
    overtimeHourly: overtimePay && overtimeHours ? overtimePay / overtimeHours : null,
  }
}
