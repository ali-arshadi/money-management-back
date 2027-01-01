from datetime import timedelta
from django.db.models import Q
from calendar import monthrange
from django.core.exceptions import ValidationError as DjangoValidationError
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.models import User
from django.contrib.auth.password_validation import validate_password
from django.db import transaction, IntegrityError
from django.db.models import Sum
from django.middleware.csrf import get_token
from django.views.decorators.csrf import csrf_protect
from rest_framework import serializers as s
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from django.shortcuts import get_object_or_404
from .models import Node, Entry, EntryChange


STARTERS = [
    ("Salary", "income", "salary", "teal"),
    ("Freelance", "income", "work", "blue"),
    ("Interest", "income", "growth", "violet"),
    ("Bonus", "income", "gift", "amber"),
    ("Groceries", "expense", "basket", "teal"),
    ("Rent", "expense", "home", "violet"),
    ("Transport", "expense", "bus", "blue"),
    ("Utilities", "expense", "bolt", "amber"),
    ("Dining", "expense", "food", "rose"),
    ("Health", "expense", "health", "cyan"),
    ("Entertainment", "expense", "cinema", "pink"),
    ("Gifts", "expense", "gift", "orange"),
]
CATEGORY_ICONS = [
    "salary",
    "work",
    "growth",
    "home",
    "basket",
    "bus",
    "bolt",
    "food",
    "health",
    "cinema",
    "gift",
    "study",
    "travel",
    "clothing",
    "pet",
    "fitness",
    "tag",
]
ACCOUNT_ICONS = ["bank", "wallet", "card", "cash", "savings"]


class Credentials(s.Serializer):
    starters = s.BooleanField(default=True)
    username = s.CharField(
        max_length=150, validators=User._meta.get_field("username").validators
    )
    password = s.CharField(trim_whitespace=False, max_length=256)
    mode = s.ChoiceField(choices=["login", "register"])


class Profile(s.ModelSerializer):
    class Meta:
        model = User
        fields = ["username", "first_name", "email"]
        read_only_fields = ["username"]


@api_view(["GET", "POST", "PATCH", "DELETE"])
@permission_classes([AllowAny])
@csrf_protect
def session(r):
    user = r.user
    if r.method == "DELETE":
        logout(r)
        user = None
    elif r.method == "POST":
        form = Credentials(data=r.data)
        form.is_valid(raise_exception=True)
        data = form.validated_data
        starters = data.pop("starters")
        if data.pop("mode") == "register":
            try:
                with transaction.atomic():
                    user = User(username=data["username"])
                    validate_password(data["password"], user)
                    user = User.objects.create_user(**data)
                    if starters:
                        Node.objects.bulk_create(
                            [
                                Node(
                                    owner=user,
                                    name=name,
                                    kind=kind,
                                    icon=icon,
                                    color=color,
                                )
                                for name, kind, icon, color in STARTERS
                            ]
                        )
            except IntegrityError:
                raise s.ValidationError("Username unavailable")
            except DjangoValidationError as e:
                raise s.ValidationError(e.messages)
        else:
            user = authenticate(r, **data)
            if not user:
                raise s.ValidationError("Invalid credentials")
        login(r, user)
    elif r.method == "PATCH":
        if not user.is_authenticated:
            return Response(status=403)
        form = Profile(user, data=r.data, partial=True)
        form.is_valid(raise_exception=True)
        form.save()
    latest = None
    if user and user.is_authenticated and user.username == "demo":
        last = (
            Entry.objects.filter(
                debit__owner=user, credit__owner=user, retirement__isnull=True
            )
            .order_by("-date")
            .values_list("date", flat=True)
            .first()
        )
        if last:
            latest = last.strftime("%Y-%m")
    return Response(
        dict(
            demo_month=latest,
            csrf=get_token(r),
            user=Profile(user).data if user and user.is_authenticated else None,
        )
    )


class AccountSettings(s.ModelSerializer):
    icon = s.ChoiceField(choices=ACCOUNT_ICONS + CATEGORY_ICONS, required=False)
    color = s.ChoiceField(
        choices=["teal", "blue", "violet", "amber", "rose", "cyan", "pink", "orange"],
        required=False,
    )

    def validate(self, data):
        kind = self.instance.kind if self.instance else data["kind"]
        icons = ACCOUNT_ICONS if kind in ("account", "wallet") else CATEGORY_ICONS
        if "icon" in data and data["icon"] not in icons:
            raise s.ValidationError("Choose an icon for this type.")
        return data

    class Meta:
        model = Node
        fields = ["id", "name", "archived", "icon", "color"]


@api_view(["PATCH"])
@transaction.atomic
def account(r, pk):
    node = get_object_or_404(
        Node.objects.select_for_update(),
        owner=r.user,
        kind__in=["account", "wallet", "income", "expense"],
        pk=pk,
    )
    form = AccountSettings(node, data=r.data, partial=True)
    form.is_valid(raise_exception=True)
    try:
        with transaction.atomic():
            form.save()
    except IntegrityError:
        raise s.ValidationError("Name already used")
    return Response(form.data)


class NodeForm(AccountSettings):
    kind = s.ChoiceField(choices=["account", "wallet", "income", "expense"])
    archived = s.BooleanField(read_only=True)
    opening_balance = s.DecimalField(
        max_digits=18, decimal_places=2, write_only=True, required=False
    )
    opening_date = s.DateField(write_only=True, required=False)

    def validate(self, data):
        super().validate(data)
        if data.get("opening_balance"):
            if data["kind"] not in ("account", "wallet"):
                raise s.ValidationError(
                    "Only accounts and wallets can have opening balances."
                )
            if not data.get("opening_date"):
                raise s.ValidationError("Choose an opening date.")
        return data

    def create(self, data):
        amount = data.pop("opening_balance", 0)
        date = data.pop("opening_date", None)
        node = super().create(data)
        if amount:
            equity, _ = Node.objects.get_or_create(
                owner=node.owner, kind="equity", name="Opening balance"
            )
            debit, credit = (node, equity) if amount > 0 else (equity, node)
            Entry.objects.create(
                debit=debit,
                credit=credit,
                amount=abs(amount),
                date=date,
                note="Opening balance",
            )
        return node

    class Meta:
        model = Node
        fields = [
            *AccountSettings.Meta.fields,
            "kind",
            "opening_balance",
            "opening_date",
        ]


@api_view(["POST"])
def nodes(r):
    form = NodeForm(data=r.data)
    form.is_valid(raise_exception=True)
    try:
        with transaction.atomic():
            form.save(owner=r.user)
    except IntegrityError:
        raise s.ValidationError("Name already used")
    return Response(form.data, status=201)


class Posting(s.ModelSerializer):
    class Meta:
        model = Entry
        fields = ["id", "debit", "credit", "amount", "date", "note"]

    def get_fields(self):
        fields = super().get_fields()
        for side in ("debit", "credit"):
            fields[side].queryset = self.context["nodes"]
        return fields

    def validate(self, data):
        d, c = data["debit"], data["credit"]
        locked = list(
            self.context["nodes"]
            .filter(pk__in=[d.pk, c.pk])
            .order_by("pk")
            .select_for_update()
        )
        if any(n.archived or n.kind == "equity" for n in locked):
            raise s.ValidationError("Choose active accounts and categories.")
        if (
            d == c
            or data["amount"] <= 0
            or d.kind == "income"
            or c.kind == "expense"
            or (d.kind == "expense" and c.kind == "income")
        ):
            raise s.ValidationError("Invalid posting")
        return data


@api_view(["GET", "POST"])
@transaction.atomic
def entries(r):
    owned = Node.objects.filter(owner=r.user).order_by("id")
    if r.method == "POST":
        form = Posting(data=r.data, context={"nodes": owned})
        form.is_valid(raise_exception=True)
        form.save()
        return Response(form.data, status=201)
    month = s.DateField(input_formats=["%Y-%m"]).run_validation(r.GET.get("month"))
    history = Entry.objects.filter(
        retirement__isnull=True,
        debit__owner=r.user,
        credit__owner=r.user,
        date__lte=month.replace(day=monthrange(month.year, month.month)[1]),
    )
    previous_end = (
        month - timedelta(days=1) if month.year > 1 or month.month > 1 else None
    )
    previous = None
    if previous_end:
        totals = history.filter(
            date__range=(previous_end.replace(day=1), previous_end)
        ).aggregate(
            income=Sum("amount", filter=Q(credit__kind="income")),
            spent=Sum("amount", filter=Q(debit__kind="expense")),
        )
        previous = {key: format(value or 0, ".2f") for key, value in totals.items()}
    balances = {}
    for side, sign in [("debit", 1), ("credit", -1)]:
        for row in history.values(side).annotate(total=Sum("amount")):
            key = row[side]
            balances[key] = balances.get(key, 0) + sign * row["total"]
    return Response(
        dict(
            previous=previous,
            nodes=NodeForm(owned, many=True).data,
            balances={k: format(v, ".2f") for k, v in balances.items()},
            entries=Posting(
                history.filter(date__gte=month).order_by("-date", "-id"),
                many=True,
                context={"nodes": owned},
            ).data,
        )
    )


@api_view(["GET", "PUT", "DELETE"])
@transaction.atomic
def entry(r, pk):
    owned = Entry.objects.filter(debit__owner=r.user, credit__owner=r.user)
    context = {"nodes": Node.objects.filter(owner=r.user)}
    if r.method == "GET":
        current = get_object_or_404(owned, pk=pk)
        revisions = []
        for_version = current
        while (
            change := EntryChange.objects.filter(replacement=for_version, actor=r.user)
            .select_related("original")
            .first()
        ):
            revisions.append(
                {
                    "changed_at": change.created_at,
                    "previous": Posting(change.original, context=context).data,
                }
            )
            for_version = change.original
        return Response(
            {
                "entry": Posting(current, context=context).data,
                "history": revisions,
                "active": not hasattr(current, "retirement"),
            }
        )
    # Lock before checking retirement so competing writers cannot both replace a posting.
    original = get_object_or_404(owned.select_for_update(of=("self",)), pk=pk)
    if original.debit.archived or original.credit.archived:
        raise s.ValidationError(
            "Restore the account or category before changing its transactions."
        )
    if "equity" in (original.debit.kind, original.credit.kind):
        raise s.ValidationError(
            "Opening balances cannot be changed as regular transactions."
        )
    if EntryChange.objects.filter(original=original).exists():
        return Response(
            {"detail": "This transaction has already changed. Refresh and try again."},
            status=409,
        )
    replacement = None
    if r.method == "PUT":
        form = Posting(data=r.data, context=context)
        form.is_valid(raise_exception=True)
        replacement = form.save()
    EntryChange.objects.create(original=original, replacement=replacement, actor=r.user)
    return Response(form.data if replacement else {"deleted": pk})
