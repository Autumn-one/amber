from __future__ import annotations

from _test_support import IsolatedEspansoTestCase
from helper import store


class TagTests(IsolatedEspansoTestCase):
    def test_tag_name_is_required_and_case_insensitively_unique(self) -> None:
        with self.assertRaises(ValueError):
            store.create_tag("   ")

        first = store.create_tag("Work")
        duplicate = store.create_tag("work")
        self.assertEqual(first["id"], duplicate["id"])

    def test_description_can_be_cleared(self) -> None:
        tag = store.create_tag("Temporary", description="remove me")
        self.assertTrue(store.update_tag(tag["id"], description=""))
        self.assertEqual(store.get_tag_by_id(tag["id"])["description"], "")

    def test_default_tag_cannot_be_deleted_through_store(self) -> None:
        default_id = store.get_default_tag_id()
        self.assertFalse(store.delete_tag(default_id))
        self.assertIsNotNone(store.get_tag_by_id(default_id))

    def test_rename_is_case_insensitively_unique_and_default_name_is_fixed(self) -> None:
        store.create_tag("Work")
        second = store.create_tag("Personal")
        self.assertFalse(store.update_tag(second["id"], name="work"))
        self.assertEqual(store.get_tag_by_id(second["id"])["name"], "Personal")
        self.assertFalse(store.update_tag(store.get_default_tag_id(), name="Other"))

    def test_tag_color_requires_hex_rgb(self) -> None:
        with self.assertRaises(ValueError):
            store.create_tag("Invalid", "red")
        tag = store.create_tag("Valid", "#AABBCC")
        self.assertFalse(store.update_tag(tag["id"], color="rgb(0,0,0)"))
        self.assertEqual(store.get_tag_by_id(tag["id"])["color"], "#AABBCC")


if __name__ == "__main__":
    import unittest

    unittest.main()
