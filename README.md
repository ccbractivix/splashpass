# splashpass
Splash Pass reservations

## The Apollo Room event inquiries

The public form at `/apollo-room` collects name, email, phone, event type,
and an event date (or an indication that no specific date is planned).
It sends inquiries to `njones@holidayinnclub.com` through the existing SendGrid
integration, with the respondent's email as Reply-To.

Set `SENDGRID_API_KEY` and use a SendGrid-verified sender for `MAIL_FROM`
(default: `noreply@ccbrsplashpass.com`). The inquiry recipient is independent
of the problem report form's `MAIL_RECIPIENT` setting. No database changes
are required.
