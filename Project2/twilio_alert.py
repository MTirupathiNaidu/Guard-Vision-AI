# twilio_alert.py
from twilio.rest import Client
import traceback

def send_sms(twilio_sid, twilio_token, from_number, to_number, location_text="Unknown location"):
    try:
        client = Client(twilio_sid, twilio_token)
        body = f"ALERT: Person may be in danger. Location: {location_text}"
        message = client.messages.create(body=body, from_=from_number, to=to_number)
        print("[twilio] SMS sent, sid:", message.sid)
        return True, str(message.sid)
    except Exception as e:
        print("[twilio] SMS error:", traceback.format_exc())
        return False, str(e)

def make_call(twilio_sid, twilio_token, from_number, to_number):
    try:
        client = Client(twilio_sid, twilio_token)
        twiml = '<Response><Say voice="alice">Alert. A person may be in danger. Please check immediately.</Say></Response>'
        call = client.calls.create(twiml=twiml, from_=from_number, to=to_number)
        print("[twilio] Call initiated, sid:", call.sid)
        return True, str(call.sid)
    except Exception as e:
        print("[twilio] Call error:", traceback.format_exc())
        return False, str(e)
