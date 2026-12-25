package com.soumenprogramming.ai_code_reviewer.controller;

import com.soumenprogramming.ai_code_reviewer.exception.ApiExceptionHandler;
import com.soumenprogramming.ai_code_reviewer.service.PullRequestReviewService;
import org.junit.jupiter.api.Test;
import org.springframework.http.MediaType;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.setup.MockMvcBuilders;

import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.when;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

class ApiErrorTests {

	private final PullRequestReviewService reviewService = mock(PullRequestReviewService.class);
	private final MockMvc mockMvc = MockMvcBuilders
		.standaloneSetup(new CodeReviewController(null, reviewService, null))
		.setControllerAdvice(new ApiExceptionHandler())
		.build();

	@Test
	void missingOrInvalidBodyIsABadRequest() throws Exception {
		mockMvc.perform(post("/api/review").contentType(MediaType.APPLICATION_JSON))
			.andExpect(status().isBadRequest());
		mockMvc.perform(post("/api/review").contentType(MediaType.APPLICATION_JSON).content("{oops"))
			.andExpect(status().isBadRequest())
			.andExpect(jsonPath("$.message").value("Request body is missing or is not valid JSON."));
	}

	@Test
	void wrongMethodAndContentTypeKeepTheirStatus() throws Exception {
		mockMvc.perform(get("/api/review")).andExpect(status().isMethodNotAllowed());
		mockMvc.perform(post("/api/review").contentType(MediaType.TEXT_PLAIN).content("x"))
			.andExpect(status().isUnsupportedMediaType());
	}

	@Test
	void reviewWithRulesUsesPost() throws Exception {
		String url = "https://github.com/acme/shop/pull/7";
		when(reviewService.reviewPullRequestWithRules(eq(url), any())).thenReturn("fine");
		String body = """
			{"prUrl": "%s", "rulePacks": [{"name": "API", "rules": ["Validate input."]}]}
			""".formatted(url);

		mockMvc.perform(post("/api/reviews/pull-request").contentType(MediaType.APPLICATION_JSON).content(body))
			.andExpect(status().isOk())
			.andExpect(jsonPath("$.review").value("fine"));
		mockMvc.perform(post("/api/reviews/pull-request").contentType(MediaType.APPLICATION_JSON).content("{}"))
			.andExpect(status().isBadRequest());
		mockMvc.perform(get("/api/reviews/pull-request")).andExpect(status().isMethodNotAllowed());
	}
}
