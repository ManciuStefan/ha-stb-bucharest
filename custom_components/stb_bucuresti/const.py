"""Constants for the STB București integration."""

from datetime import timedelta
import logging

DOMAIN = "stb_bucuresti"
LOGGER = logging.getLogger(__package__)

TIMETABLE_URL = "https://gtfs.tpbi.ro/regional/BUCHAREST-REGION.zip"
TRIP_UPDATES_URL = "https://gtfs.tpbi.ro/api/gtfs-rt/tripUpdates"

UPDATE_INTERVAL = timedelta(seconds=30)
TIMETABLE_CHECK_INTERVAL = timedelta(hours=24)

# A feed or a vehicle that stopped reporting for this long is not live any more.
MAX_AGE = timedelta(minutes=10)
# A vehicle stays listed as "now" for this long after its predicted time.
DEPARTED_GRACE = timedelta(seconds=30)
MAX_NEXT_ARRIVALS = 5

SUBENTRY_TYPE_STOP = "stop"
CONF_STOP_ID = "stop_id"
CONF_LINES = "lines"
