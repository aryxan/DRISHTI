class ZoneIntrusionDetector:

    def __init__(self):
        self.previous_zone_status = {}

    def check_intrusion(self, track_id, point_x, point_y,
                        zone_x1, zone_y1, zone_x2, zone_y2):

        inside_zone = (
            zone_x1 <= point_x <= zone_x2 and
            zone_y1 <= point_y <= zone_y2
        )

        previous_status = self.previous_zone_status.get(
            track_id, False
        )

        intrusion_detected = inside_zone and not previous_status

        self.previous_zone_status[track_id] = inside_zone

        return intrusion_detected