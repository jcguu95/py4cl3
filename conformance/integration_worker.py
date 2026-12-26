"""Test-owned independent Python peer; all message processing is production."""
import argparse
import json
import os
import select
import socket
from py4c_components.composition import Peer
from .integration_fixtures import install


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--fd", type=int, required=True)
    args = parser.parse_args()
    peer = Peer("server", connection=socket.socket(fileno=args.fd))
    install(peer)
    try:
        while not peer.transport.closed:
            peer.step()
            if not peer.transport.closed:
                select.select([peer.transport.socket], [peer.transport.socket] if peer.transport.outgoing else [], [], 0.002)
        peer.close()
    finally:
        print(json.dumps({"pid": os.getpid(), "effects": peer.trace, "roots": peer.root_trace,
                          "protocol_errors": peer.protocol_errors, "counter": peer.fixture_state["counter"]}), flush=True)


if __name__ == "__main__":
    main()
