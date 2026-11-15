import { describe, expect, test } from 'vitest';
import {
  fmtMoney, fmtMoneyCompact, fmtRate, fmtHours, fmtRatio, fmtPct, fmtKm, fmtMin,
  fmtNumber, fmtSig, initials, groupColor, groupName, ratioTone, splitClock,
  fmtSigned, GROUPS, ACCENT, firstName, shortName, fmtKmLong, fmtLocalClock, fmtDataDay, sessionDataDay,
} from './format';

describe('the city clock and the data day (read as written, never in the browser time zone)', () => {
  test("a city's local time from an ISO time with its offset", () => {
    expect(fmtLocalClock('2026-11-15T09:59:26-05:00')).toBe('Sun 09:59');
    expect(fmtLocalClock('2026-11-20T18:00:00+05:30')).toBe('Fri 18:00');
    expect(fmtLocalClock('2026-11-16T00:04:59Z')).toBe('Mon 00:04');
    expect(fmtLocalClock(null)).toBe('–');
    expect(fmtLocalClock('soon')).toBe('–');
  });
  test('the day of data a session replays', () => {
    expect(fmtDataDay('2016-03-27T09:58:04')).toBe('Sun 27 Mar 2016');
    expect(fmtDataDay('2024-03-01')).toBe('Fri 1 Mar 2024');
    expect(fmtDataDay('2019-03-31T23:59:59')).toBe('Sun 31 Mar 2019');
    expect(fmtDataDay(undefined)).toBe('–');
  });
  test('the data day moves on with the simulated clock, past midnight too', () => {
    const s = { data_window: ['2024-02-25', '2024-03-03'], t: 5 * 86400 + 18 * 3600, sim_iso: '2024-03-01T18:00:00' };
    expect(sessionDataDay(s)).toBe('Fri 1 Mar 2024');
    expect(sessionDataDay({ ...s, t: 6 * 86400 + 60 })).toBe('Sat 2 Mar 2024');
    expect(sessionDataDay({ sim_iso: '2016-03-27T09:58:04' })).toBe('Sun 27 Mar 2016'); // an older server
    expect(sessionDataDay(null)).toBe('–');
  });
});

describe('money', () => {
  test('dollars: two decimals below 1000, grouping above', () => {
    expect(fmtMoney(12.4, '$')).toBe('$12.40');
    expect(fmtMoney(0, '$')).toBe('$0.00');
    expect(fmtMoney(1234.5, '$')).toBe('$1,235');
    expect(fmtMoney(-3.2, '$')).toBe('-$3.20');
  });
  test('rupees: whole numbers with Indian grouping', () => {
    expect(fmtMoney(186.4, '₹')).toBe('₹186');
    expect(fmtMoney(1234567, '₹')).toBe('₹12,34,567');
    expect(fmtMoney(-40, '₹')).toBe('-₹40');
  });
  test('explicit decimals and missing values', () => {
    expect(fmtMoney(5, '$', { decimals: 0 })).toBe('$5');
    expect(fmtMoney(5.257, '₹', { decimals: 1 })).toBe('₹5.3');
    expect(fmtMoney(null, '$')).toBe('–');
    expect(fmtMoney(undefined)).toBe('–');
    expect(fmtMoney(NaN, '$')).toBe('–');
  });
  test('default currency is $', () => {
    expect(fmtMoney(2)).toBe('$2.00');
  });
  test('compact money', () => {
    expect(fmtMoneyCompact(950, '$')).toBe('$950');
    expect(fmtMoneyCompact(48912, '$')).toBe('$48.9k');
    expect(fmtMoneyCompact(2_340_000, '$')).toBe('$2.34M');
    expect(fmtMoneyCompact(489_312, '₹')).toBe('₹4.89 L');
    expect(fmtMoneyCompact(12_300_000, '₹')).toBe('₹1.23 Cr');
    expect(fmtMoneyCompact(8_400, '₹')).toBe('₹8.4k');
    expect(fmtMoneyCompact(null, '₹')).toBe('–');
  });
  test('rate per hour', () => {
    expect(fmtRate(31.2, '$')).toBe('$31.20/h');
    expect(fmtRate(105.3, '₹')).toBe('₹105/h');
    expect(fmtRate(null, '₹')).toBe('–');
  });
});

describe('hours, ratios and other numbers', () => {
  test('hours always have one decimal', () => {
    expect(fmtHours(12.345)).toBe('12.3 h');
    expect(fmtHours(0)).toBe('0.0 h');
    expect(fmtHours(61)).toBe('61.0 h');
    expect(fmtHours(null)).toBe('–');
    expect(fmtHours(3.25, { unit: false })).toBe('3.3');
  });
  test('ratios always have two decimals', () => {
    expect(fmtRatio(0.9666)).toBe('0.97');
    expect(fmtRatio(1)).toBe('1.00');
    expect(fmtRatio(1.538)).toBe('1.54');
    expect(fmtRatio(null)).toBe('–');
    expect(fmtRatio(Infinity)).toBe('–');
  });
  test('percent, km, minutes', () => {
    expect(fmtPct(0.923)).toBe('92%');
    expect(fmtPct(0.9234, 1)).toBe('92.3%');
    expect(fmtPct(null)).toBe('–');
    expect(fmtKm(4.234)).toBe('4.2 km');
    expect(fmtKm(12)).toBe('12.0 km');
    expect(fmtMin(12.4)).toBe('12 min');
    expect(fmtMin(0.4)).toBe('<1 min');
    expect(fmtMin(75)).toBe('1 h 15 min');
    expect(fmtMin(null)).toBe('–');
  });
  test('plain numbers and significant digits', () => {
    expect(fmtNumber(1234.4)).toBe('1,234');
    expect(fmtNumber(3.14159, 2)).toBe('3.14');
    expect(fmtSig(2.9712)).toBe('2.97');
    expect(fmtSig(0.011)).toBe('0.011');
    expect(fmtSig(12.345)).toBe('12.3');
    expect(fmtSig(1240.6)).toBe('1,241');
    expect(fmtSig(0)).toBe('0');
    expect(fmtSig(null)).toBe('–');
    expect(fmtSig(2.9712, '₹')).toBe('2.97'); // safe as a (value, currency) column formatter
  });
  test('signed numbers', () => {
    expect(fmtSigned(2.345, 1)).toBe('+2.3');
    expect(fmtSigned(-0.5, 1)).toBe('−0.5');
    expect(fmtSigned(0, 1)).toBe('0.0');
  });
});

describe('labels', () => {
  test('first and short names, the way the server shortens them', () => {
    expect(firstName('Ramesh Kumar')).toBe('Ramesh');
    expect(firstName('Maria C.')).toBe('Maria');
    expect(firstName('Driver 12')).toBe('Driver 12');
    expect(firstName('Mohan')).toBe('Mohan');
    expect(firstName('')).toBe('');
    expect(shortName('Ramesh Kumar')).toBe('Ramesh K.');
    expect(shortName('Maria C.')).toBe('Maria C.');
    expect(shortName('Mohan')).toBe('Mohan');
    expect(shortName('Driver 12')).toBe('Driver 12');
  });
  test('long distances drop the decimal from 100 km', () => {
    expect(fmtKmLong(6.24)).toBe('6.2 km');
    expect(fmtKmLong(28.4)).toBe('28.4 km');
    expect(fmtKmLong(312.4)).toBe('312 km');
    expect(fmtKmLong(null)).toBe('–');
  });
  test('initials', () => {
    expect(initials('Ramesh Kumar')).toBe('RK');
    expect(initials('Carlos M.')).toBe('CM');
    expect(initials('Mohan')).toBe('M');
    expect(initials('')).toBe('?');
    expect(initials(null)).toBe('?');
  });
  test('groups', () => {
    expect(groupColor(0)).toBe('#3B82F6');
    expect(groupColor(1)).toBe('#F97316');
    expect(groupColor(2)).toBe('#8B5CF6');
    expect(groupColor(9)).toBe('#9CA3AF');
    expect(groupName(0)).toBe('Full-time');
    expect(groupName(1)).toBe('Part-time');
    expect(groupName(2)).toBe('In-between');
    expect(GROUPS).toHaveLength(3);
    expect(ACCENT).toBe('#10B981');
  });
  test('ratio tone: 1.00 is fair', () => {
    expect(ratioTone(1.0)).toBe('good');
    expect(ratioTone(0.95)).toBe('good');
    expect(ratioTone(1.2)).toBe('warn');
    expect(ratioTone(0.8)).toBe('warn');
    expect(ratioTone(1.54)).toBe('bad');
    expect(ratioTone(null)).toBe('none');
  });
  test('clock split', () => {
    expect(splitClock('Fri 18:04')).toEqual({ day: 'Fri', time: '18:04' });
    expect(splitClock('18:04')).toEqual({ day: '', time: '18:04' });
    expect(splitClock(null)).toEqual({ day: '', time: '--:--' });
  });
});
