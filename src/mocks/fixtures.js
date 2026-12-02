import pickleball from "@/assets/images/pickleball.jpg";
import basketball from "@/assets/images/basketball.jpg";

// Illustrative content only. Replace with approved facility assets and API data.
export const facility = {
  id: "rim-and-rally",
  name: "Rim & Rally Sports Hub",
  sports: ["pickleball", "basketball"],
  hours: "Daily, 8:00 AM–12:00 AM",
  amenities: ["Indoor courts", "Court lighting", "Seating area", "Parking"],
  courts: [
    { id: "pickleball-1", sport: "pickleball", name: "Pickleball Courts", label: "Pickleball", image: pickleball, alt: "Indoor pickleball court with a net across the marked playing surface" },
    { id: "basketball-1", sport: "basketball", name: "Basketball Half-Court", label: "Basketball", image: basketball, alt: "Indoor basketball half-court with a hoop above the painted key" },
  ],
};
