import unittest

from collector.address_matching import matches_strogino_7k1, normalize_address_text


class AddressMatchingTests(unittest.TestCase):
    def test_matches_house_with_compact_and_spaced_notation(self):
        self.assertTrue(matches_strogino_7k1("Москва, Строгинский бульвар, 7к1"))
        self.assertTrue(matches_strogino_7k1("Строгинский бульвар, д. 7 к 1"))

    def test_rejects_other_house_numbers(self):
        self.assertFalse(matches_strogino_7k1("Строгинский бульвар, 1"))
        self.assertFalse(matches_strogino_7k1("Строгинский бульвар, 7"))
        self.assertFalse(matches_strogino_7k1("Строгинский бульвар, 17к1"))

    def test_normalizes_case_and_yo(self):
        self.assertEqual(
            normalize_address_text("СТРОГИНСКИЙ БУЛЬВАР"),
            "строгинский бульвар",
        )


if __name__ == "__main__":
    unittest.main()
