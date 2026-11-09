"""Twilio chores for the phone line, using the keys in main-ivr/.env.

  env\\Scripts\\python.exe twilio_setup.py check                  what the account can do (trial or not, number, verified phones)
  env\\Scripts\\python.exe twilio_setup.py webhook [public_url]   point your Twilio number at this laptop (run\\start-backend.ps1 does it)
  env\\Scripts\\python.exe twilio_setup.py call +9198XXXXXXXX     Twilio rings that phone and plays the phone line (no international call needed)
"""
import os
import sys

from dotenv import load_dotenv

HERE = os.path.dirname(os.path.abspath(__file__))
load_dotenv(os.path.join(HERE, '.env'))

SID = os.getenv('TWILIO_ACCOUNT_SID', '')
TOKEN = os.getenv('TWILIO_AUTH_TOKEN', '')
NUMBER = os.getenv('TWILIO_PHONE_NUMBER') or os.getenv('TWILIO_FROM_NUMBER') or ''
PATH = os.getenv('IVR_PATH', 'ivr').strip('/')


def public_url(arg=None):
    url = (arg or os.getenv('PUBLIC_URL') or os.getenv('NGROK_URL') or '').strip().rstrip('/')
    if url and not url.startswith('http'):
        url = 'https://' + url
    return url


def client():
    if not (SID and TOKEN):
        sys.exit('Set TWILIO_ACCOUNT_SID and TWILIO_AUTH_TOKEN in main-ivr/.env first (Twilio Console -> Account Info).')
    from twilio.rest import Client
    return Client(SID, TOKEN)


def my_number(c):
    if not NUMBER:
        sys.exit('Set TWILIO_PHONE_NUMBER in main-ivr/.env (Twilio Console -> Phone Numbers -> Active numbers).')
    found = c.incoming_phone_numbers.list(phone_number=NUMBER, limit=1)
    if not found:
        sys.exit(f'{NUMBER} is not a number on this Twilio account. Check TWILIO_PHONE_NUMBER (format +15551234567).')
    return found[0]


def check():
    c = client()
    account = c.api.v2010.accounts(SID).fetch()
    print(f'Account: {account.friendly_name}  type={account.type}  status={account.status}')
    if account.type == 'Trial':
        print('  Trial: Twilio blocks <ConversationRelay> on trial accounts, so spoken complaints and questions will not')
        print('  work (key-press menus and status only). Upgrade in the Console - see run/SETUP-YOUR-ACCOUNTS.md, step 2b.')
    n = my_number(c)
    print(f'Number:  {n.phone_number}  voice webhook: {n.voice_url or "(not set)"} ({n.voice_method})')
    verified = [v.phone_number for v in c.outgoing_caller_ids.list(limit=20)]
    print(f'Verified phones: {", ".join(verified) or "(none)"}')


def webhook(arg=None):
    url = public_url(arg)
    if not url:
        sys.exit('No public address: pass it, or set PUBLIC_URL in main-ivr/.env.')
    target = f'{url}/{PATH}/twiml' if PATH else f'{url}/twiml'
    n = my_number(client())
    if n.voice_url == target and n.voice_method == 'POST':
        print(f'Twilio number {n.phone_number} already rings {target}')
        return
    n.update(voice_url=target, voice_method='POST')
    print(f'Twilio number {n.phone_number} now rings {target}')


def call(to):
    url = public_url()
    c = client()
    my_number(c)
    target = f'{url}/{PATH}/twiml' if PATH else f'{url}/twiml'
    placed = c.calls.create(to=to, from_=NUMBER, url=target, method='POST')
    print(f'Calling {to} ... (call {placed.sid}); answer it to hear the phone line.')


if __name__ == '__main__':
    args = sys.argv[1:]
    if not args or args[0] not in ('check', 'webhook', 'call') or (args[0] == 'call' and len(args) < 2):
        sys.exit(__doc__)
    {'check': lambda: check(), 'webhook': lambda: webhook(args[1] if len(args) > 1 else None),
     'call': lambda: call(args[1])}[args[0]]()
