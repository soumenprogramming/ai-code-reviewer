package com.soumenprogramming.ai_code_reviewer.service;

import com.soumenprogramming.ai_code_reviewer.config.GitHubProperties;
import com.soumenprogramming.ai_code_reviewer.exception.ApplicationException;
import com.sun.net.httpserver.HttpServer;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.http.HttpStatus;
import tools.jackson.databind.ObjectMapper;

import java.io.IOException;
import java.net.InetAddress;
import java.net.InetSocketAddress;
import java.net.http.HttpClient;
import java.nio.charset.StandardCharsets;
import java.util.List;
import java.util.concurrent.CopyOnWriteArrayList;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertThrows;

class PrivateRepositoryTests {

	private static final String PR_URL = "https://github.com/acme/shop/pull/7";
	private static final String FILES = """
		[{"filename": "App.java", "status": "modified", "additions": 1, "deletions": 0, "patch": "+x"}]
		""";

	private final GitHubProperties properties = new GitHubProperties();
	private final List<String> requests = new CopyOnWriteArrayList<>();
	private String repository;
	private HttpServer server;

	@BeforeEach
	void startServer() throws IOException {
		server = HttpServer.create(new InetSocketAddress(InetAddress.getLoopbackAddress(), 0), 0);
		server.createContext("/", exchange -> {
			String path = exchange.getRequestURI().getPath();
			requests.add(path);
			byte[] body = (path.endsWith("/files") ? FILES : repository).getBytes(StandardCharsets.UTF_8);
			exchange.sendResponseHeaders(200, body.length);
			exchange.getResponseBody().write(body);
			exchange.close();
		});
		server.start();
		properties.setToken("token");
		properties.setApiBaseUrl("http://" + server.getAddress().getHostString() + ":" + server.getAddress().getPort());
	}

	@AfterEach
	void stopServer() {
		server.stop(0);
	}

	@Test
	void publicRepositoryIsFetched() {
		repository = "{\"private\": false}";
		assertEquals(1, fetch());
	}

	@Test
	void privateOrUnknownRepositoryIsRefusedBeforeReadingCode() {
		for (String answer : List.of("{\"private\": true}", "{}", "not json")) {
			repository = answer;
			ApplicationException exception = assertThrows(ApplicationException.class, this::fetch);
			assertEquals(HttpStatus.NOT_FOUND, exception.getStatus());
		}
		assertEquals(List.of("/repos/acme/shop", "/repos/acme/shop", "/repos/acme/shop"), requests);
	}

	@Test
	void privateRepositoryCanBeAllowed() {
		repository = "{\"private\": true}";
		properties.setAllowPrivateRepos(true);
		assertEquals(1, fetch());
	}

	private int fetch() {
		return new GitHubPullRequestService(HttpClient.newHttpClient(), new ObjectMapper(), properties)
			.fetchPullRequestReviewData(PR_URL).files().size();
	}
}
