"""WebSocket message vocabulary shared by the cloud gateway and the shop agent."""

HELLO = "hello"
HELLO_OK = "hello_ok"
HELLO_REJECTED = "hello_rejected"
QUERY = "query"
RESULT = "result"
ERROR = "error"
ROTATE_TOKEN = "rotate_token"
ROTATE_TOKEN_ACK = "rotate_token_ack"
UPDATE = "update"
UPDATE_ACK = "update_ack"

# Rejection reasons. The agent stops retrying on the fatal ones.
REJECT_BAD_HELLO = "bad_hello"
REJECT_INCOMPATIBLE = "incompatible_protocol"
REJECT_INVALID_CREDENTIALS = "invalid_credentials"
REJECT_REVOKED = "revoked"
REJECT_UPGRADE_REQUIRED = "upgrade_required"
FATAL_REJECTIONS = frozenset({REJECT_INVALID_CREDENTIALS, REJECT_REVOKED})

MAX_MESSAGE_BYTES = 4 * 1024 * 1024
