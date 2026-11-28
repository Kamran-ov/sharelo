from django.db import migrations
from django.utils import timezone


def mark_google_profiles_verified(apps, schema_editor):
    # Google sign-in counts as verified (ticket 028); Google already verified these addresses.
    Profile = apps.get_model("accounts", "Profile")
    Profile.objects.filter(google_sub__isnull=False, email_verified_at__isnull=True).update(
        email_verified_at=timezone.now()
    )


class Migration(migrations.Migration):
    dependencies = [("accounts", "0005_email_verification_and_requests")]

    operations = [migrations.RunPython(mark_google_profiles_verified, migrations.RunPython.noop)]
