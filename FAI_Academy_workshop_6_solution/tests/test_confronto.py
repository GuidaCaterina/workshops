import unittest
from scripts.retrieval.fase_2 import vettori_ordinati


class ConfrontoTest(unittest.TestCase):
    def test_api_order_and_missing_vectors(self):
        self.assertEqual(vettori_ordinati([{'index': 1, 'embedding': [2]},
                                          {'index': 0, 'embedding': [1]}], 2, 1), [[1], [2]])
        with self.assertRaises(ValueError):
            vettori_ordinati([{'index': 0, 'embedding': [1]}], 2, 1)


if __name__ == '__main__':
    unittest.main()
