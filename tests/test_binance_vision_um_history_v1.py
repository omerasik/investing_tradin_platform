"""The Binance Vision reader against invented files in the published layout. Nothing is downloaded."""
import io
import tempfile
import unittest
import zipfile
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal as D
from hashlib import sha256
from pathlib import Path
from unittest.mock import patch

from trade_platform import binance_vision_um_history_v1 as bv
from trade_platform.binance_vision_um_history_v1 import (
    BinanceHistoryError,
    HistoryFileV1,
    download_v1,
    files_v1,
    market_history_v1,
    months_v1,
)
from trade_platform.funding_series_v1 import FundingSeriesError
from trade_platform.strategy_lab_study_v1 import UNTOUCHED_HOLDOUT_BOUNDARY_V1

JUNE, JULY = date(2026, 6, 1), date(2026, 7, 1)
HEADERS = {True: bv._KLINE_HEADER, False: bv._FUNDING_HEADER}


def stamp(at):
    return int(at.timestamp() * 1000)


def hours(file):
    first = datetime(*(file.day or file.month).timetuple()[:3], tzinfo=UTC)
    end = first + timedelta(days=1) if file.day else datetime(*bv._next(file.month).timetuple()[:3], tzinfo=UTC)
    return [first + timedelta(hours=n) for n in range((end - first) // timedelta(hours=1))]


def lines(file, *, skip=()):
    """Trade prices move with the hour of the year; the mark price is always one higher."""
    if file.family == "fundingRate":
        return [f"{stamp(at) + 7},8,{'1.5E-7' if at.hour else '-0.0001'}" for at in hours(file) if at.hour % 8 == 0]
    out, lift = [], file.family == "markPriceKlines"
    for at in hours(file):
        if at.date() in skip:
            continue
        price = 100 + (at.timetuple().tm_yday * 24 + at.hour) * 7 % 11 + lift
        out.append(f"{stamp(at)},{price}.5,{price + 2},{price - 1},{price}.25,3.5,{stamp(at) + 3_599_999},1,1,1,1,0")
    return out


def packed(file, rows, *, header=True, member=None):
    text = "\n".join([*([HEADERS[file.family != "fundingRate"]] if header else []), *rows]) + "\n"
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr(member or f"{file.name}.csv", text)
    return buffer.getvalue()


def write(root, file, rows=None, **more):
    target, content = root / file.path, packed(file, lines(file) if rows is None else rows, **more)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(content)
    target.with_name(f"{target.name}.CHECKSUM").write_text(f"{sha256(content).hexdigest()}  {target.name}\n")


def store(root, first, last, symbol="BTCUSDT"):
    for file in files_v1(symbol, first, last):
        write(root, file)


def history(root, first=JULY, last=JULY, timeframe="1h"):
    return market_history_v1(root, "BTCUSDT", first, last, timeframe=timeframe)


class HistoryTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        store(self.root, JUNE, JULY)
        self.klines, self.mark, self.rates = files_v1("BTCUSDT", JULY, JULY)

    def refused(self, code, error=BinanceHistoryError):
        return self.assertRaisesRegex(error, code)

    def test_hours_and_payments_keep_the_published_values(self):
        found = history(self.root, JUNE)
        # The last hour is left out: the payment at its close is in the file of August, which holds the holdout.
        self.assertEqual((found.bars.size, found.bars.open_at[0], found.bars.close_at[-1]), (61 * 24 - 1, datetime(2026, 6, 1, tzinfo=UTC), datetime(2026, 7, 31, 23, tzinfo=UTC)))
        self.assertEqual((found.missing_hours, found.incomplete_bars, found.odd_intervals, len(found.funding.at)), (0, 0, 0, 61 * 3))
        first = lines(files_v1("BTCUSDT", JUNE, JUNE)[0])[0].split(",")
        self.assertEqual([found.bars.open[0], found.bars.high[0], found.bars.low[0], found.bars.close[0]], [D(v) for v in first[1:5]])
        self.assertEqual((found.funding.at[0], found.funding.rate[:2], found.funding.price[0]), (datetime(2026, 6, 1, tzinfo=UTC), (D("-0.0001"), D("0.00000015")), found.bars.open[0] + 1))

    def test_longer_bars_are_made_of_their_hours(self):
        one, four, day = (history(self.root, timeframe=t).bars for t in ("1h", "4h", "1d"))
        self.assertEqual((four.size, day.size, day.close_at[-1]), (31 * 6 - 1, 30, datetime(2026, 7, 31, tzinfo=UTC)))
        self.assertEqual((four.open[1], four.high[1], four.low[1], four.close[1], four.volume[1]), (one.open[4], max(one.high[4:8]), min(one.low[4:8]), one.close[7], D(14)))

    def test_files_without_a_header_are_read_too(self):
        before = history(self.root)
        write(self.root, self.klines, header=False)
        self.assertEqual(history(self.root).bars, before.bars)

    def test_a_day_the_month_lacks_comes_from_its_daily_file(self):
        whole, lost = history(self.root), {date(2026, 7, 1), date(2026, 7, 20)}
        write(self.root, self.klines, lines(self.klines, skip=lost))
        self.assertEqual((history(self.root).missing_hours, history(self.root).bars.size), (24, 29 * 24 - 1))  # what comes before the first hour is not missing
        for day in lost:
            write(self.root, HistoryFileV1("klines", "BTCUSDT", JULY, day))
        self.assertEqual((history(self.root).bars, history(self.root).missing_hours), (whole.bars, 0))
        self.assertNotEqual(history(self.root).files_hash, whole.files_hash)

    def test_a_payment_without_its_price_is_refused(self):
        write(self.root, self.mark, lines(self.mark, skip={date(2026, 7, 9)}))
        with self.refused("no_mark_price_at_a_payment"):
            history(self.root)

    def test_payment_intervals(self):
        rows = lines(self.rates)
        write(self.root, self.rates, [*rows[:5], *rows[6:]])
        with self.refused("missing_or_out_of_order", FundingSeriesError):
            history(self.root)
        # The venue goes from 8 to 4 hours: the first record that names 4 came after 8.
        four = [f"{stamp(at)},4,0.0001" for at in hours(self.rates) if at.hour % 4 == 0 and at >= datetime(2026, 7, 11, tzinfo=UTC)]
        write(self.root, self.rates, [*rows[:30], *four])
        found = history(self.root)
        self.assertEqual((found.odd_intervals, set(found.funding.interval_seconds[:31]), set(found.funding.interval_seconds[31:])), (1, {28_800}, {14_400}))

    def test_damaged_or_foreign_files_are_refused(self):
        good = lines(self.klines)
        cut = good[0].split(",")
        for code, rows, more in (
            ("row_malformed", [good[0] + ",1"], {}), ("row_malformed", [], {}), ("time_is_not_a_full_hour", [good[0].replace(cut[0], str(int(cut[0]) + 1))], {}),
            ("time_outside_the_month", lines(files_v1("BTCUSDT", JUNE, JUNE)[0]), {}), ("hours_out_of_order", [good[1], good[0]], {}), ("hours_out_of_order", [good[0], good[0]], {}),
            ("close_time_unexpected", [good[0].replace(cut[6], str(int(cut[6]) + 1))], {}), ("number_malformed", [good[0].replace(cut[1], "NaN")], {}),
            ("archive_member_unexpected", good, {"member": "other.csv"}),
        ):
            with self.subTest(code):
                write(self.root, self.klines, rows, **more)
                with self.refused(code):
                    history(self.root)
        write(self.root, self.klines)
        path = self.root / self.klines.path
        path.write_bytes(path.read_bytes() + b"x")
        with self.refused("checksum_mismatch"):
            history(self.root)
        path.unlink()
        with self.refused("file_missing"):
            history(self.root)

    def test_scope(self):
        self.assertEqual(UNTOUCHED_HOLDOUT_BOUNDARY_V1.month, 8)
        for first, last, code in ((JULY, date(2026, 8, 1), "month_reaches_the_holdout"), (JULY, JUNE, "months_invalid"), (date(2026, 7, 2), date(2026, 7, 2), "months_invalid")):
            with self.subTest(code), self.refused(code):
                months_v1(first, last)
        self.assertEqual(months_v1(date(2025, 12, 1), date(2026, 1, 1)), [date(2025, 12, 1), date(2026, 1, 1)])
        with self.refused("symbol_not_approved"):
            files_v1("DOGEUSDT", JULY, JULY)
        with self.refused("day_invalid"):
            HistoryFileV1("klines", "BTCUSDT", JULY, date(2026, 6, 1))
        with self.refused("timeframe_not_supported"):
            history(self.root, timeframe="5m")
        with self.refused("address_outside_the_archive"):
            bv.fetch_v1("https://example.com/x.zip")


class DownloadTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root, self.source = Path(folder.name) / "to", Path(folder.name) / "from"
        self.files, self.asked = files_v1("BTCUSDT", JULY, JULY), []
        lost = {date(2026, 7, 5), date(2026, 7, 6)}
        for file in self.files:
            write(self.source, file, lines(file, skip=lost) if file.family == "klines" else None)
        write(self.source, HistoryFileV1("klines", "BTCUSDT", JULY, date(2026, 7, 5)))  # the 6th is published nowhere
        self.enterContext(patch.dict(bv.TERMS_V1, {"sha256": sha256(b"terms").hexdigest()}))

    def fetch(self, url):
        self.asked.append(url)
        if url == bv.TERMS_URL_V1:
            return b"terms"
        path = self.source / url.removeprefix(bv.BASE_URL_V1)
        return path.read_bytes() if path.exists() else None

    def test_missing_days_are_fetched_and_nothing_twice(self):
        self.assertEqual(download_v1(self.root, self.files, fetch=self.fetch), (4, 0))
        self.assertEqual(history(self.root).missing_hours, 24)
        self.asked.clear()
        self.assertEqual(download_v1(self.root, self.files, fetch=self.fetch), (0, 4))
        self.assertEqual([url for url in self.asked if "07-06" not in url], [bv.TERMS_URL_V1])

    def test_changed_terms_stop_the_download_before_any_file(self):
        with self.assertRaisesRegex(BinanceHistoryError, "terms_changed"):
            download_v1(self.root, self.files, fetch=lambda url: self.asked.append(url) or b"new terms")
        self.assertEqual((self.asked, self.root.exists()), ([bv.TERMS_URL_V1], False))

    def test_a_damaged_or_missing_file_is_not_stored(self):
        path = self.source / self.files[0].path
        path.write_bytes(path.read_bytes()[:-1])
        with self.assertRaisesRegex(BinanceHistoryError, "checksum_mismatch"):
            download_v1(self.root, self.files, fetch=self.fetch)
        path.unlink()
        with self.assertRaisesRegex(BinanceHistoryError, "file_not_published"):
            download_v1(self.root, self.files, fetch=self.fetch)
        self.assertFalse((self.root / self.files[0].path).exists())


if __name__ == "__main__":
    unittest.main()


class MarkBarTests(unittest.TestCase):
    def test_a_mark_hour_whose_traded_hour_is_missing_still_counts(self):
        start = datetime(2024, 1, 1, tzinfo=UTC)
        one = D(100)

        def hour(n, high=one):
            return (start + timedelta(hours=n), one, high, one, one, one)

        traded = [hour(n) for n in (0, 1, 3, 4, 5, 6, 7)]  # the hour at 02:00 was not published
        marks = [hour(0), hour(1), hour(2, high=D(300)), *(hour(n) for n in range(3, 8))]
        bars, incomplete = bv.bars_of_hours_v1(traded, 4, marks)
        self.assertEqual((bars.size, incomplete), (2, 1))
        self.assertEqual(bars.marks[0][1], D(300))  # the mark that could liquidate a position held through it
        with self.assertRaises(BinanceHistoryError):
            bv.bars_of_hours_v1(traded, 4, marks[:1] + marks[2:])  # 01:00  # a traded hour without its mark is refused
