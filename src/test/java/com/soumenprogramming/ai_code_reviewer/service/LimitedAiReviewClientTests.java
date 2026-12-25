package com.soumenprogramming.ai_code_reviewer.service;

import com.soumenprogramming.ai_code_reviewer.exception.ApplicationException;
import org.junit.jupiter.api.Test;
import org.springframework.http.HttpStatus;

import java.time.Clock;
import java.time.Instant;
import java.time.ZoneOffset;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.when;

class LimitedAiReviewClientTests {

	private final Clock clock = mock(Clock.class);
	private final LimitedAiReviewClient client = new LimitedAiReviewClient(prompt -> "ok", 2, 10, clock);

	LimitedAiReviewClientTests() {
		when(clock.getZone()).thenReturn(ZoneOffset.UTC);
		when(clock.instant()).thenReturn(Instant.parse("2026-01-01T10:00:00Z"));
	}

	@Test
	void stopsAtDailyLimitAndStartsAgainNextDay() {
		client.review("a");
		client.review("a");
		assertEquals(HttpStatus.TOO_MANY_REQUESTS, statusOf("a"));

		when(clock.instant()).thenReturn(Instant.parse("2026-01-02T00:00:00Z"));
		assertEquals("ok", client.review("a"));
	}

	@Test
	void refusesLargePromptsWithoutUsingTheLimit() {
		for (int i = 0; i < 3; i++) {
			assertEquals(HttpStatus.CONTENT_TOO_LARGE, statusOf("12345678901"));
		}
		assertEquals("ok", client.review("1234567890"));
	}

	private HttpStatus statusOf(String prompt) {
		return assertThrows(ApplicationException.class, () -> client.review(prompt)).getStatus();
	}
}
