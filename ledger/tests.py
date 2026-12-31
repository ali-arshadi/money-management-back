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
        for pair in [
            (a, a),
            (i, e),
            (e, i),
            (other.pk, a),
            (a, w, "-1"),
            (a, w, "0.001"),
        ]:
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

    def test_revisions(self):
        a, w, i, e = self.ids
        original = self.post(a, i, "25.10").json()
        url = f"/api/entries/{original['id']}/"

        def report(month):
            return self.client.get("/api/entries/?month=" + month).json()

        self.assertEqual(
            self.client.put(
                url, {**original, "amount": "0"}, content_type="application/json"
            ).status_code,
            400,
        )
        self.assertEqual(report("2026-12")["entries"], [original])
        revised = self.client.put(
            url,
            {**original, "date": "2027-01-02", "amount": "24.90", "debit": w},
            content_type="application/json",
        ).json()
        self.assertEqual(report("2026-12")["balances"], {})
        self.assertEqual(
            report("2027-01")["balances"], {str(w): "24.90", str(i): "-24.90"}
        )
        self.assertEqual(self.client.delete(url).status_code, 409)
        path = f"/api/entries/{revised['id']}/"
        self.assertEqual(
            self.client.get(path).json()["history"][0]["previous"], original
        )
        self.assertEqual(self.client.delete(path).status_code, 200)
        self.assertFalse(self.client.get(path).json()["active"])
        self.assertEqual(report("2027-02")["balances"], {})
        self.assertEqual(Entry.objects.count(), 2)

    def test_private_entry(self):
        a, w, i, e = self.ids
        data = self.post(a, i).json()
        url = f"/api/entries/{data['id']}/"
        other = User.objects.create_user("other")
        foreign = Node.objects.create(owner=other, name="Other", kind="wallet")
        self.assertEqual(
            self.client.put(
                url, {**data, "debit": foreign.pk}, content_type="application/json"
            ).status_code,
            400,
        )
        self.client.force_login(other)
        for method in ["get", "put", "delete"]:
            self.assertEqual(getattr(self.client, method)(url).status_code, 404)
