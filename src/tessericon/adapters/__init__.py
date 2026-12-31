from .afisha import Afisha
from .bn_team import BNTeam
from .cultural import Cultural
from .fest import Fest
from .iticket import ITicket
from .livetickets import LiveTickets
from .mticket import MTicket
from .tynda import Tynda

REGISTRY = {
    cls.source: cls
    for cls in (ITicket, LiveTickets, Afisha, MTicket, Fest, Cultural, Tynda, BNTeam)
}
