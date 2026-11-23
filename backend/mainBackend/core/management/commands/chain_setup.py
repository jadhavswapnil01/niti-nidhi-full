"""Deploy the certificate registry contract and record existing certificates on the blockchain.

    python manage.py chain_setup              # deploy if this network has no contract yet, then anchor
    python manage.py chain_setup --redeploy   # a new contract (e.g. after wiping the local chain)
    python manage.py chain_setup --status     # what is deployed and how much is recorded

Local chain: Anvil in Docker (run/start-backend.ps1 starts it on http://127.0.0.1:8545, chain id 31337).
Polygon Amoy testnet: set CHAIN_RPC_URL, CHAIN_ID=80002, CHAIN_PRIVATE_KEY (a wallet with test POL from the faucet)
and CHAIN_EXPLORER_URL in backend/.env, then run this command.
"""
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from core import chain
from core.models import ChainBatch, ChainDeployment, IssuedDocument


class Command(BaseCommand):
    help = 'Deploy the NitiNidhiRegistry contract and anchor certificates'

    def add_arguments(self, parser):
        parser.add_argument('--redeploy', action='store_true', help='deploy a new contract even if one exists')
        parser.add_argument('--status', action='store_true', help='only show what is deployed')

    def handle(self, *args, **opts):
        current = ChainDeployment.objects.filter(active=True, chain_id=settings.CHAIN_ID).first()
        if opts['status']:
            if not current:
                self.stdout.write(f'No contract on chain {settings.CHAIN_ID} yet.')
                return
            recorded = IssuedDocument.objects.filter(metadata__chain__contract=current.address).count()
            self.stdout.write(f'Contract {current.address} on chain {current.chain_id} (since {current.deployed_at:%d %b %Y %H:%M}); '
                              f'{ChainBatch.objects.filter(deployment=current).count()} batches, '
                              f'{recorded} of {IssuedDocument.objects.count()} certificates recorded.')
            return
        if current and not opts['redeploy']:
            try:
                code = chain.get_chain().w3.eth.get_code(current.address)
            except Exception as exc:
                raise CommandError(f'Cannot reach {settings.CHAIN_RPC_URL}: {exc}. Is the chain running?')
            if len(code) == 0:  # a wiped local chain: the address holds no contract any more
                self.stdout.write(self.style.WARNING('The contract is gone from this chain (was it reset?); deploying again.'))
                current = None
        if not current or opts['redeploy']:
            try:
                address, tx = chain.deploy()
            except chain.ChainUnavailable as exc:
                raise CommandError(str(exc))
            ChainDeployment.objects.filter(chain_id=settings.CHAIN_ID).update(active=False)
            current = ChainDeployment.objects.create(chain_id=settings.CHAIN_ID, address=address, tx_hash=tx,
                                                     rpc_url=settings.CHAIN_RPC_URL)
            self.stdout.write(self.style.SUCCESS(f'Deployed NitiNidhiRegistry at {address} (tx {tx[:18]}...)'))
        stats = chain.anchor_pending()
        self.stdout.write(f'Anchoring: {stats}')
