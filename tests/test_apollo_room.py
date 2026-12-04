import os
import re
import unittest
from datetime import timedelta
from unittest.mock import patch
from urllib.error import URLError

with patch.dict(os.environ, {'DATABASE_URL': 'sqlite:///:memory:'}):
    import app as splashpass


class ApolloRoomTests(unittest.TestCase):
    def setUp(self):
        self.client = splashpass.app.test_client()
        self.payload = {
            'name': 'Alex Example',
            'email': 'alex@example.com',
            'phone': '(321) 555-0100',
            'event_date': (splashpass.today_eastern() + timedelta(days=30)).isoformat(),
            'event_type': 'Wedding',
        }
        response = self.client.get('/apollo-room')
        self.assertEqual(response.status_code, 200)
        page = response.get_data(as_text=True)
        self.assertNotIn('<nav class="navbar', page)
        self.payload['csrf_token'] = re.search(
            r'name="csrf_token" value="([^"]+)"', page,
        ).group(1)

    def test_navigation_remains_on_other_pages(self):
        response = self.client.get('/')
        self.assertIn(b'<nav class="navbar', response.data)

    @patch('app.send_apollo_inquiry_email', return_value=202)
    def test_dated_inquiry_and_success_redirect(self, send):
        response = self.client.post('/apollo-room', data=self.payload)
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.location, '/apollo-room')
        send.assert_called_once_with(
            'Alex Example', 'alex@example.com', '(321) 555-0100',
            splashpass.date.fromisoformat(self.payload['event_date']), 'Wedding',
        )
        response = self.client.get(response.location)
        self.assertIn(b'Someone from our events team will contact you soon.', response.data)

    @patch('app.send_apollo_inquiry_email', return_value=202)
    def test_unscheduled_inquiry_ignores_stale_date(self, send):
        self.payload.update(no_specific_date='1', event_date='not-a-date')
        response = self.client.post('/apollo-room', data=self.payload)
        self.assertEqual(response.status_code, 302)
        self.assertIsNone(send.call_args.args[3])

    @patch('app.send_apollo_inquiry_email')
    def test_invalid_fields_do_not_send(self, send):
        for field, value in (
            ('name', ''), ('name', 'a' * 201),
            ('email', 'invalid'), ('email', 'alex@invalid'),
            ('email', 'alex@example.com\nBcc:spam@example.com'),
            ('phone', ''), ('phone', 'abc'), ('phone', '321-555-010'),
            ('phone', '1321-555-0100'), ('phone', 'abc3215550100'),
            ('event_type', ''), ('event_type', 'Unlisted'),
            ('event_date', ''), ('event_date', '2027-02-30'),
            ('event_date', (splashpass.today_eastern() - timedelta(days=1)).isoformat()),
        ):
            with self.subTest(field=field, value=value):
                response = self.client.post(
                    '/apollo-room', data={**self.payload, field: value},
                )
                self.assertEqual(response.status_code, 400)
        send.assert_not_called()

    @patch('app.send_apollo_inquiry_email')
    def test_csrf_required(self, send):
        self.payload.pop('csrf_token')
        response = self.client.post('/apollo-room', data=self.payload)
        self.assertEqual(response.status_code, 400)
        send.assert_not_called()

    @patch('app.send_apollo_inquiry_email', side_effect=URLError('Unavailable'))
    def test_delivery_exception_preserves_values_and_reports_failure(self, send):
        with self.assertLogs(splashpass.app.logger, level='ERROR'):
            response = self.client.post('/apollo-room', data=self.payload)
        self.assertEqual(response.status_code, 503)
        self.assertIn(b'There was a problem sending your inquiry.', response.data)
        self.assertIn(b'value="Alex Example"', response.data)
        self.assertNotIn(b'Your inquiry has been submitted.', response.data)

    @patch('app.send_apollo_inquiry_email', return_value=500)
    def test_unsuccessful_delivery_status_is_not_success(self, send):
        with self.assertLogs(splashpass.app.logger, level='ERROR'):
            response = self.client.post('/apollo-room', data=self.payload)
        self.assertEqual(response.status_code, 503)
        self.assertNotIn(b'Your inquiry has been submitted.', response.data)

    @patch('app.send_apollo_inquiry_email')
    def test_validation_preserves_and_escapes_values(self, send):
        self.payload.update(name='<script>alert(1)</script>', event_type='')
        response = self.client.post('/apollo-room', data=self.payload)
        self.assertIn(b'&lt;script&gt;alert(1)&lt;/script&gt;', response.data)
        self.assertNotIn(b'<script>alert(1)</script>', response.data)
        send.assert_not_called()

    @patch.dict(os.environ, {'SENDGRID_API_KEY': 'test-key', 'MAIL_FROM': 'sender@example.com'})
    @patch('app.sendgrid.SendGridAPIClient')
    def test_sendgrid_recipient_reply_to_and_contents(self, client):
        client.return_value.client.mail.send.post.return_value.status_code = 202
        for event_date in (splashpass.date(2027, 6, 15), None):
            with self.subTest(event_date=event_date):
                status = splashpass.send_apollo_inquiry_email(
                    'Alex Example', 'alex@example.com', '(321) 555-0100',
                    event_date, 'Conference',
                )
                self.assertEqual(status, 202)
                mail = client.return_value.client.mail.send.post.call_args.kwargs['request_body']
                self.assertEqual(mail['from']['email'], 'sender@example.com')
                self.assertEqual(
                    mail['personalizations'][0]['to'],
                    [{'email': 'njones@holidayinnclub.com'}],
                )
                self.assertEqual(mail['reply_to']['email'], 'alex@example.com')
                body = mail['content'][0]['value']
                for value in ('Alex Example', 'alex@example.com', '(321) 555-0100', 'Conference'):
                    self.assertIn(value, body)
                self.assertIn(
                    event_date.isoformat() if event_date else 'No specific date yet', body,
                )

    @patch.dict(os.environ, {'SENDGRID_API_KEY': ''})
    def test_missing_sendgrid_configuration_reports_failure(self):
        with self.assertLogs(splashpass.app.logger, level='ERROR'):
            response = self.client.post('/apollo-room', data=self.payload)
        self.assertEqual(response.status_code, 503)
        self.assertIn(b'There was a problem sending your inquiry.', response.data)


if __name__ == '__main__':
    unittest.main()
