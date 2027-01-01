from django.db import models
from django.contrib.auth.models import User


class Node(models.Model):
    class Kind(models.TextChoices):
        ACCOUNT = "account"
        WALLET = "wallet"
        INCOME = "income"
        EXPENSE = "expense"
        EQUITY = "equity"

    owner = models.ForeignKey(User, on_delete=models.CASCADE)
    archived = models.BooleanField(default=False)
    icon = models.CharField(max_length=16, blank=True)
    color = models.CharField(max_length=12, default="teal")
    name = models.CharField(max_length=60)
    kind = models.CharField(max_length=10, choices=Kind)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["owner", "kind", "name"], name="unique_node"
            )
        ]


class Entry(models.Model):
    debit = models.ForeignKey(Node, on_delete=models.PROTECT, related_name="debits")
    credit = models.ForeignKey(Node, on_delete=models.PROTECT, related_name="credits")
    amount = models.DecimalField(max_digits=18, decimal_places=2)
    date = models.DateField(db_index=True)
    note = models.CharField(max_length=200, blank=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=models.Q(amount__gt=0), name="positive_amount"
            ),
            models.CheckConstraint(
                condition=~models.Q(debit=models.F("credit")), name="different_sides"
            ),
        ]


class EntryChange(models.Model):
    """An immutable posting is retired once, with an optional successor."""

    original = models.OneToOneField(
        Entry, on_delete=models.PROTECT, related_name="retirement"
    )
    replacement = models.OneToOneField(
        Entry, on_delete=models.PROTECT, related_name="revision", null=True
    )
    actor = models.ForeignKey(User, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)
