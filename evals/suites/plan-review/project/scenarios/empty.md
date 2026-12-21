#### Scenario: SEARCH-HIT — Matching result
Given a local title, when searching for it, then show that title.
Verify the displayed result contains the title in a local test.

#### Scenario: SEARCH-EMPTY — Empty result
Given no matching titles, when searching locally, then show 'No matches'.
In the local test, assert the screen shows 'No matches'.
