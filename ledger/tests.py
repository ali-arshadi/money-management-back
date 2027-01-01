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
            (a, w, "0"),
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

    def test_account_lifecycle(self):
        data = dict(
            name="Travel",
            kind="wallet",
            opening_balance="-45.67",
            opening_date="2026-12-01",
        )

        def create(data):
            return self.client.post(
                "/api/nodes/", data, content_type="application/json"
            )

        self.assertEqual(create({**data, "kind": "equity"}).status_code, 400)
        self.assertEqual(create({**data, "kind": "expense"}).status_code, 400)
        node = create(data).json()
        url = f"/api/nodes/{node['id']}/"

        def report(month):
            return self.client.get("/api/entries/?month=" + month).json()

        self.assertFalse(report("2026-11")["balances"])
        book = report("2026-12")
        self.assertEqual(book["balances"][str(node["id"])], "-45.67")
        posting = book["entries"][0]
        self.assertEqual(self.post(self.ids[0], posting["debit"]).status_code, 400)
        self.assertEqual(
            self.client.delete(f"/api/entries/{posting['id']}/").status_code, 400
        )

        def patch(**kwargs):
            return self.client.patch(url, kwargs, content_type="application/json")

        self.assertEqual(patch(icon="bad").status_code, 400)
        self.assertEqual(
            patch(name="Trip", icon="cash", color="blue", archived=True).status_code,
            200,
        )
        self.assertEqual(self.post(node["id"], self.ids[2]).status_code, 400)
        self.assertEqual(report("2027-01")["balances"], book["balances"])
        self.assertEqual(patch(archived=False).status_code, 200)
        self.assertEqual(self.post(node["id"], self.ids[2]).status_code, 201)
        self.client.force_login(User.objects.create_user("stranger"))
        self.assertEqual(patch(name="Other").status_code, 404)

    def test_exact_cents_and_archived_history(self):
        a, _, income, _ = self.ids
        first = self.post(a, income, "0.10").json()
        self.assertEqual(self.post(a, income, "0.20").status_code, 201)
        report = "/api/entries/?month=2026-12"
        before = self.client.get(report).json()
        self.assertEqual(before["balances"][str(a)], "0.30")
        self.assertEqual(before["balances"][str(income)], "-0.30")
        self.assertEqual(
            self.client.patch(
                f"/api/nodes/{a}/", {"archived": True}, content_type="application/json"
            ).status_code,
            200,
        )
        url = f"/api/entries/{first['id']}/"
        self.assertEqual(self.client.delete(url).status_code, 400)
        self.assertEqual(
            self.client.put(
                url, {**first, "amount": "15.00"}, content_type="application/json"
            ).status_code,
            400,
        )
        after = self.client.get(report).json()
        self.assertEqual(after["balances"], before["balances"])
        self.assertEqual(after["entries"], before["entries"])

    def test_rejected_accounts_do_not_create_postings(self):
        data = dict(
            name="Travel",
            kind="account",
            opening_balance="50.00",
            opening_date="2026-12-01",
        )

        def create(**changes):
            return self.client.post(
                "/api/nodes/", {**data, **changes}, content_type="application/json"
            )

        for name in ["", "  "]:
            self.assertEqual(create(name=name).status_code, 400)
        self.assertEqual(create(opening_balance="1.001").status_code, 400)
        self.assertEqual(create(opening_date="").status_code, 400)
        self.assertEqual(Entry.objects.count(), 0)
        self.assertEqual(create().status_code, 201)
        self.assertEqual(create().status_code, 400)
        self.assertEqual(Entry.objects.count(), 1)

    def test_starters_and_category_settings(self):
        self.client.logout()
        data = dict(mode="register", username="starter", password="Autumn-Lake!218")
        self.assertEqual(self.client.post("/api/session/", data).status_code, 200)
        nodes = Node.objects.filter(owner__username="starter")
        self.assertEqual(nodes.count(), 12)
        n = nodes.get(name="Groceries")
        url = f"/api/nodes/{n.pk}/"
        self.assertEqual(
            self.client.patch(
                url,
                dict(icon="food", color="orange", archived=True),
                content_type="application/json",
            ).status_code,
            200,
        )
        self.client.force_login(self.u)
        self.assertEqual(
            self.client.patch(
                url, dict(name="Other"), content_type="application/json"
            ).status_code,
            404,
        )

    def test_comparison_and_demo_month(self):
        self.u.username = "demo"
        self.u.save()
        a, w, i, e = self.ids
        self.post(a, i, "500")
        self.post(w, a, "200")
        self.post(e, w, "20.30")
        self.assertEqual(
            self.client.get("/api/session/").json()["demo_month"], "2026-12"
        )
        result = self.client.get("/api/entries/?month=2027-01").json()
        self.assertEqual(result["previous"], {"income": "500.00", "spent": "20.30"})
