from django.test import TestCase, Client
from django.contrib.auth.models import User
from .models import Node, Entry


class LedgerTests(TestCase):
    def setUp(self):
        self.u = User.objects.create_user("one")
        self.client.force_login(self.u)
        self.ids = [
            Node.objects.create(owner=self.u, name=k, kind=k).pk
            for k in ["account", "wallet", "income", "expense"]
        ]

    def post(self, d, c, amount="0.10"):
        return self.client.post(
            "/api/entries/",
            dict(debit=d, credit=c, amount=amount, date="2026-12-31"),
            content_type="application/json",
        )

    def test_month(self):
        a, w, i, e = self.ids
        for d, c in [(a, i), (w, a), (e, w)]:
            self.assertEqual(self.post(d, c).status_code, 201)

        def month(m):
            return self.client.get("/api/entries/?month=" + m).json()

        self.assertEqual(month("2026-11")["balances"], {})
        self.assertEqual(len(month("2026-12")["entries"]), 3)
        self.assertEqual(
            month("2027-01")["balances"],
            dict(zip(map(str, self.ids), ["0.00", "0.00", "-0.10", "0.10"])),
        )

    def test_invalid(self):
        a, w, i, e = self.ids
        other = Node.objects.create(
            owner=User.objects.create_user("two"), kind="wallet", name="private"
        )
        for pair in [(a, a), (i, e), (e, i), (other.pk, a), (a, w, "-1"), (a, w, "0.001")]:
            self.assertEqual(self.post(*pair).status_code, 400)
        self.assertFalse(Entry.objects.exists())

    def test_session(self):
        client = Client(enforce_csrf_checks=True)
        url = "/api/session/"
        csrf = client.get(url).json()["csrf"]
        data = dict(mode="register", username="new", password="testOnly!349812")
        self.assertEqual(client.post(url, data).status_code, 403)
        self.assertEqual(
            client.post(url, data, HTTP_X_CSRFTOKEN=csrf).json()["user"]["username"],
            "new",
        )
