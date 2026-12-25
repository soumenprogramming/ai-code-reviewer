package com.soumenprogramming.ai_code_reviewer.config;

import org.springframework.boot.context.properties.ConfigurationProperties;

@ConfigurationProperties(prefix = "app.ai")
public class AiReviewerProperties {

	private boolean enabled;
	private String apiKey;
	private String model = "gpt-5.4-mini";
	private int maxReviewsPerDay = 50;
	private int maxPromptChars = 200_000;

	public boolean isEnabled() {
		return enabled;
	}

	public void setEnabled(boolean enabled) {
		this.enabled = enabled;
	}

	public String getApiKey() {
		return apiKey;
	}

	public void setApiKey(String apiKey) {
		this.apiKey = apiKey;
	}

	public String getModel() {
		return model;
	}

	public void setModel(String model) {
		this.model = model;
	}

	public int getMaxReviewsPerDay() {
		return maxReviewsPerDay;
	}

	public void setMaxReviewsPerDay(int maxReviewsPerDay) {
		this.maxReviewsPerDay = maxReviewsPerDay;
	}

	public int getMaxPromptChars() {
		return maxPromptChars;
	}

	public void setMaxPromptChars(int maxPromptChars) {
		this.maxPromptChars = maxPromptChars;
	}
}
