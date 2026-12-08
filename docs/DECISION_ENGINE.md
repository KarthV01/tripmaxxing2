# Trip decision engine contract

Import `rankTripOptions`, `TripOption`, and `DecisionContext` from `frontend/src/decisionEngine.ts`. The function ranks caller-supplied candidates for `food`, `activity`, `destination`, `lodging`, or `transport` and returns `{ option, score, contributions }[]` in recommendation order. Use the first result for a recommendation and the rest for alternatives. An empty list means no eligible candidates. Candidate IDs must be unique within a category.

Provide the actual cost of the decision in USD, including all nights or passengers when applicable. Pass `maxCostUsd` as the remaining amount allocated to this decision. Provide confirmed dietary accommodations and accessibility features as normalized tags. Avoided tags match categories, names, or other supplied tags case-insensitively after trimming. Supply travel time from the current location when available. Otherwise, the engine estimates proximity using coordinates. For transport use `durationMin` for the journey itself.

| Category | Strongest preference signals | Additional inputs |
| --- | --- | --- |
| Food | Cuisine and meal style | Dietary needs, crowd, local travel time |
| Activity | Interests and setting | Avoided activities, pace, ticket policy, variety |
| Destination | Interests and setting | Travel from origin, crowd, estimated visit cost |
| Lodging | Proximity and amenities | Nightly or stay budget, accessibility, crowd |
| Transport | Mode and journey time | Route cost, accessibility, proximity to departure |

All categories consider price and rating. Hard filters enforce the decision budget, avoided tags, required accessibility, meal dietary coverage, ticket policy, current availability, and any supplied time limit. Weights are initial product heuristics. Missing soft metadata earns no points for that signal. Ties resolve by lower cost and then ascending ID. Contributions show the points awarded by each signal on a 0–100 scale in total.

The itinerary screen uses food and activity rankings to compare alternatives that the backend has checked for budget and scheduling constraints. The backend optimizer builds and routes the day-by-day schedule. Destination, lodging, and transport are available for callers with appropriate candidate data. Ranking does not fetch places, infer opening hours, reserve bookings, or allocate the whole trip budget across categories.
