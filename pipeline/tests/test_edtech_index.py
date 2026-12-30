import unittest
from unittest import mock

import edtech_index

HEAD = [
    "My Index,,,,,,,,,",
    'Baseline Allocation per Stock:,"$1,000",,Daily Index Change ($):,-$999.00,,,,,',
    'Total Index Value:,"$3,000.00",,Daily Index Change (%):,-9.99%,,,,,',
    ",,,,,,,,,",
    "Ticker,Tag,Company Name,Country,Segment,Live Price,1-Day Change %,Value,YTD Start,YTD %",
]


def row(ticker, day, ytd):
    return f'{ticker},X:{ticker},{ticker} Inc,Canada,LMS,$1.00,{day},"$1,000.00",$1.00,{ytd}'


def fetch(*rows):
    response = mock.Mock(ok=True, status_code=200, text="\n".join(HEAD + list(rows)))
    with mock.patch("edtech_index.requests.get", return_value=response):
        return edtech_index.fetch_index_snapshot("sheet-id")


class FetchIndexSnapshotTests(unittest.TestCase):
    def test_day_move_is_the_average_of_the_company_rows_not_the_summary_cell(self):
        snapshot = fetch(row("AAA", "3.00%", "10.00%"), row("BBB", "-1.00%", "-4.00%"), row("CCC", "-5.00%", "0.00%"))
        self.assertEqual(snapshot["daily_change_percent"], -1.0)
        self.assertEqual(snapshot["ytd_change_percent"], 2.0)
        self.assertEqual(snapshot["constituent_count"], 3)

    def test_a_company_with_no_figure_is_left_out_of_the_average(self):
        snapshot = fetch(row("AAA", "2.00%", "1.00%"), row("BBB", "#N/A", ""))
        self.assertEqual(snapshot["daily_change_percent"], 2.0)
        self.assertEqual(snapshot["constituent_count"], 2)

    def test_no_company_figures_means_no_day_move(self):
        self.assertIsNone(fetch(row("AAA", "", ""))["daily_change_percent"])

    def test_no_companies_is_refused(self):
        with self.assertRaises(edtech_index.EdtechIndexError):
            fetch()


if __name__ == "__main__":
    unittest.main()
