import base64
import os
import sqlite3
import unittest
from unittest.mock import patch

import support


class VaultTests(unittest.TestCase):
    def setUp(self):
        from app import vault

        self.vault = vault

    def test_key_is_32_bytes_from_override(self):
        self.assertEqual(self.vault.key(), bytes(range(32)))

    def test_bad_override_raises(self):
        with patch.dict(os.environ, {"JARVIS_VAULT_KEY": base64.b64encode(b"short").decode()}):
            with self.assertRaises(self.vault.VaultError):
                self.vault.key()

    def test_roundtrip(self):
        blob = self.vault.seal(b"heart rate 61", b"health")
        self.assertTrue(blob.startswith(b"v1"))
        self.assertNotIn(b"heart rate", blob)
        self.assertEqual(self.vault.unseal(blob, b"health"), b"heart rate 61")
        self.assertEqual(self.vault.unseal(self.vault.seal(b""), b""), b"")

    def test_two_seals_differ(self):
        self.assertNotEqual(self.vault.seal(b"same"), self.vault.seal(b"same"))

    def test_tampered_blob_raises(self):
        blob = bytearray(self.vault.seal(b"secret"))
        blob[-1] ^= 1
        with self.assertRaises(self.vault.VaultError):
            self.vault.unseal(bytes(blob))
        for bad in (b"", b"v1", b"v2" + bytes(40), b"garbage"):
            with self.assertRaises(self.vault.VaultError):
                self.vault.unseal(bad)

    def test_wrong_key_raises(self):
        blob = self.vault.seal(b"secret")
        with patch.dict(os.environ, {"JARVIS_VAULT_KEY": base64.b64encode(bytes(32)).decode()}):
            with self.assertRaises(self.vault.VaultError):
                self.vault.unseal(blob)

    def test_wrong_aad_raises(self):
        blob = self.vault.seal(b"secret", b"one")
        with self.assertRaises(self.vault.VaultError):
            self.vault.unseal(blob, b"two")

    def test_kv_roundtrip_and_no_plaintext_in_db_file(self):
        path = support.temp_path("vault-test.sqlite3")
        connection = sqlite3.connect(path)
        self.vault.setup(connection)
        self.vault.put(connection, "face", {"marker": "PLAINTEXT-MARKER-91", "vector": [0.1, 0.2]})
        self.vault.put(connection, "face", {"marker": "PLAINTEXT-MARKER-92", "vector": [0.3]})
        connection.commit()
        self.assertEqual(self.vault.get(connection, "face")["marker"], "PLAINTEXT-MARKER-92")
        self.assertIsNone(self.vault.get(connection, "missing"))
        self.assertEqual(self.vault.get(connection, "missing", 5), 5)
        connection.close()
        self.assertNotIn(b"PLAINTEXT-MARKER", path.read_bytes())

    def test_swapped_rows_raise(self):
        connection = sqlite3.connect(":memory:")
        self.vault.setup(connection)
        self.vault.put(connection, "a", "alpha")
        self.vault.put(connection, "b", "beta")
        blob = connection.execute("SELECT blob FROM secure_kv WHERE name = 'a'").fetchone()[0]
        connection.execute("UPDATE secure_kv SET blob = ? WHERE name = 'b'", (blob,))
        with self.assertRaises(self.vault.VaultError):
            self.vault.get(connection, "b")


if __name__ == "__main__":
    unittest.main()
