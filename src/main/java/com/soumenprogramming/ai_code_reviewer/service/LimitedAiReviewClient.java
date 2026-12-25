package com.soumenprogramming.ai_code_reviewer.service;

import com.soumenprogramming.ai_code_reviewer.exception.ApplicationException;
import org.springframework.http.HttpStatus;

import java.time.Clock;
import java.time.LocalDate;

/**
 * Limits what visitors can spend on AI reviews. Counts are kept in memory, so they are per
 * running instance and start again after a restart.
 */
public class LimitedAiReviewClient implements AiReviewClient {

	private final AiReviewClient delegate;
	private final int maxReviewsPerDay;
	private final int maxPromptChars;
	private final Clock clock;

	private LocalDate day;
	private int used;

	public LimitedAiReviewClient(AiReviewClient delegate, int maxReviewsPerDay, int maxPromptChars, Clock clock) {
		this.delegate = delegate;
		this.maxReviewsPerDay = maxReviewsPerDay;
		this.maxPromptChars = maxPromptChars;
		this.clock = clock;
	}

	@Override
	public String review(String prompt) {
		if (prompt.length() > maxPromptChars) {
			throw new ApplicationException(
				HttpStatus.CONTENT_TOO_LARGE,
				"This is too large to review. Please submit less code or a smaller pull request."
			);
		}
		countReview();
		return delegate.review(prompt);
	}

	private synchronized void countReview() {
		LocalDate today = LocalDate.now(clock);
		if (!today.equals(day)) {
			day = today;
			used = 0;
		}
		if (used >= maxReviewsPerDay) {
			throw new ApplicationException(
				HttpStatus.TOO_MANY_REQUESTS,
				"The daily review limit has been reached. Please try again tomorrow."
			);
		}
		used++;
	}
}
