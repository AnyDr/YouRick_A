"""SDH publication for a single registered diagnostic ID.

A trusted supervisor supplies the active producer epoch. This client never
activates, rebinds, retries an uncertain publication, or manufactures evidence.
"""
from pathlib import Path

# Same bounded non-safety publication deadline as System Monitor.
PUBLICATION_TIMEOUT_MS = 500


class Producer:
    def __init__(self, path, *, revision, generation, epoch, data_id, access):
        from libraries.ycl.protocol import _valid_id
        from libraries.ycl.transport import LocalDealer, SharedAccess
        if not (_valid_id(generation) and _valid_id(epoch) and isinstance(access, SharedAccess)):
            raise ValueError("explicit SDH generation, grant and writer access required")
        self.revision, self.generation, self.epoch, self.data_id = revision, generation, epoch, data_id
        self.sequence = 0
        self.dealer = LocalDealer(Path(path), access=access)

    def publish(self, value, utc_ns, monotonic_ns):
        import sdh_state_v1_pb2 as wire
        import ycl_transport_v1_pb2 as transport
        from libraries.ycl.protocol import make_request_header, parse_message, validate_reply_header, ProtocolError
        if self.dealer is None:
            raise RuntimeError("retired SDH producer")
        try:
            if type(utc_ns) is not int or type(monotonic_ns) is not int or min(utc_ns, monotonic_ns) <= 0:
                raise ValueError("actual observation timestamps required")
            request = wire.Request()
            request.header.CopyFrom(make_request_header(self.epoch, PUBLICATION_TIMEOUT_MS, expected_generation=self.generation))
            self.sequence += 1
            request.publication.registry_revision = self.revision
            request.publication.sequence = self.sequence
            sample = request.publication.samples.add(id=self.data_id, provenance=wire.REPORTED)
            if value is None:
                sample.validity = wire.UNAVAILABLE
                # SDH forbids measurement age on absent values.
            else:
                sample.validity = wire.VALID
                sample.measurement_utc_ns = utc_ns
                sample.measurement_monotonic_ns = monotonic_ns
                sample.value.object.SetInParent()
                for key, item in value.items():
                    field = sample.value.object.entries.add(key=key).value
                    if item is None:
                        field.null_value = True
                    elif type(item) is bool:
                        field.boolean = item
                    elif type(item) is int and 0 <= item <= 2**53-1:
                        field.integer = item
                    elif isinstance(item, str) and len(item) <= 256:
                        field.text = item
                    else:
                        raise ValueError("unsupported diagnostic scalar")
            reply = parse_message(wire.Reply, self.dealer.exchange(request.SerializeToString(), PUBLICATION_TIMEOUT_MS))
            if not reply.HasField("header"):
                raise ProtocolError("MISSING_HEADER")
            validate_reply_header(reply.header, request.header)
            if (reply.header.result != transport.OK or reply.error_code or not reply.HasField("receipt")
                    or reply.receipt.version == 0 or reply.receipt.skipped_sequences != 0):
                raise ProtocolError("SDH_PUBLICATION_UNCONFIRMED")
        except Exception:
            self.close()
            raise

    def close(self):
        dealer, self.dealer = self.dealer, None
        if dealer is not None:
            dealer.close()


class ObservationDelivery:
    """One bounded latest semantic value; no queue, no read-time freshness.

    Discrete statuses publish changes and genuine observation confirmations;
    capacity publishes only at its periodic acquisition interval.
    """
    def __init__(self, producer, *, interval_ms, on_change):
        self.producer = producer
        self.interval_ns = interval_ms * 1_000_000
        self.on_change = on_change
        self.last = None
        self.last_ns = None
        self.revision = 0

    def observe(self, value, utc_ns, monotonic_ns):
        if self.producer is None or monotonic_ns is None:
            return False
        if self.last_ns is not None and monotonic_ns <= self.last_ns:
            return False
        changed = self.last_ns is None or value != self.last
        if (self.last_ns is not None and not (self.on_change and changed)
                and monotonic_ns - self.last_ns < self.interval_ns):
            return False
        public = value
        if self.on_change and value is not None:
            if changed:
                self.revision += 1
            public = {**value, "revision": self.revision}
        try:
            self.producer.publish(public, utc_ns, monotonic_ns)
        except Exception:
            self.close()  # No retries or fresh grant from a diagnostic owner.
            raise
        self.last = None if value is None else dict(value)
        self.last_ns = monotonic_ns
        return True

    def close(self):
        producer, self.producer = self.producer, None
        if producer is not None:
            producer.close()
