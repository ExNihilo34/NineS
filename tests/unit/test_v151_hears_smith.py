"""NineS 1.5.1: NineS hears Smith, the security agent, in #break_room and sees Smith's seat in #meeting_room."""
from services import partners, roundtable

SMITH = 1580000000000000001
PEERS = "Zapp=900000000000000003,NineS=900000000000000004,Key=900000000000000005,Meowth=900000000000000002"


def test_break_room_keeps_smith_on_the_peer_list_and_hears_smith(tmp_path):
    peers = roundtable.parse_peers(PEERS + f",Smith={SMITH}")
    assert peers["Smith"] == SMITH
    rt = roundtable.Roundtable("NineS", 42, peers, 555, str(tmp_path))
    assert rt.peer_name(SMITH) == "Smith"
    msg = roundtable.Message(SMITH, "Smith", "<@900000000000000004> A startup script changed overnight.", is_bot=True)
    assert rt.decide(msg).kind == "peer_reply"


def test_meeting_room_has_smiths_seat():
    assert partners.AGENTS[-1] == "Smith" and "Smith" not in partners.TRADERS
