import pathlib
import struct
import subprocess
import sys
import unittest

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

import recover_vendor_fec  # noqa: E402


class TestRecoverVendorFec(unittest.TestCase):
    def test_cli_help(self):
        script = REPO_ROOT / "recover_vendor_fec.py"
        result = subprocess.run(
            [sys.executable, str(script), "--help"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(result.returncode, 0, msg=result.stderr)
        self.assertIn("--input", result.stdout)
        self.assertIn("--output", result.stdout)
        self.assertIn("--verify-only", result.stdout)

    def test_init_gf256_field_order_and_tables(self):
        exp, log = recover_vendor_fec.init_gf256()
        self.assertEqual(len(exp), 512)
        self.assertEqual(len(log), 256)
        self.assertEqual(exp[0], 1)
        self.assertEqual(exp[255], 1)

        # Multiplicative group has order 255 and covers all non-zero bytes 1..255.
        self.assertEqual(set(exp[:255]), set(range(1, 256)))

        # Periodicity and exp/log inverse consistency.
        for i in range(255):
            self.assertEqual(exp[i], exp[i + 255])
            self.assertEqual(log[exp[i]], i)

    def test_init_gf256_mul_div_inverses(self):
        exp, log = recover_vendor_fec.init_gf256()
        gmul = lambda a, b: 0 if (a == 0 or b == 0) else exp[log[a] + log[b]]
        gdiv = lambda a, b: 0 if a == 0 else exp[log[a] + 255 - log[b]]

        for a in range(1, 256):
            self.assertEqual(gmul(a, 1), a)
            self.assertEqual(gmul(a, 0), 0)
            self.assertEqual(gdiv(0, a), 0)
            inv_a = gdiv(1, a)
            self.assertEqual(gmul(a, inv_a), 1)
            for b in (1, 2, 3, 17, 127, 254, 255):
                prod = gmul(a, b)
                self.assertEqual(gdiv(prod, b), a)
                self.assertEqual(gmul(gdiv(a, b), b), a)

    def test_parse_avb_hashtree_missing_footer_magic(self):
        data = b"\x00" * 128
        with self.assertRaisesRegex(ValueError, "Missing AVBf footer"):
            recover_vendor_fec.parse_avb_hashtree(data)

    def test_parse_avb_hashtree_truncated_input(self):
        with self.assertRaises(struct.error):
            recover_vendor_fec.parse_avb_hashtree(b"short")

    def test_parse_avb_hashtree_unexpected_descriptor_tag(self):
        # Craft a minimal buffer containing an AVB0 vbmeta block with descriptor tag=2
        # (hash descriptor instead of hashtree descriptor tag=1) and a valid AVBf footer.
        desc = struct.pack(">QQ", 2, 16) + (b"\x00" * 16)
        aux = desc
        vb_header = bytearray(256)
        struct.pack_into(
            ">4sIIQQIQQQQQQQQQQQI",
            vb_header,
            0,
            b"AVB0",
            1,
            0,
            0,          # auth_sz
            len(aux),   # aux_sz
            0,          # algorithm_type
            0, 0, 0, 0, 0, 0, 0, 0,
            0,          # desc_off
            len(desc),  # desc_sz
            0,
            0,
        )
        vb = bytes(vb_header) + aux
        footer = bytearray(64)
        struct.pack_into(">4sIIQQQ", footer, 0, b"AVBf", 1, 0, 4096, 0, len(vb))
        data = vb + bytes(footer)

        with self.assertRaisesRegex(ValueError, "Expected AVB Hashtree descriptor"):
            recover_vendor_fec.parse_avb_hashtree(data)


if __name__ == "__main__":
    unittest.main()
