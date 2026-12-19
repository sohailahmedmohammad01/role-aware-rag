package dev.rolerag.gateway;

import static org.assertj.core.api.Assertions.assertThat;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.multipart;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import com.jayway.jsonpath.JsonPath;
import com.sun.net.httpserver.HttpServer;
import java.io.IOException;
import java.net.InetAddress;
import java.net.InetSocketAddress;
import java.nio.charset.StandardCharsets;
import org.junit.jupiter.api.AfterAll;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.webmvc.test.autoconfigure.AutoConfigureMockMvc;
import org.springframework.http.MediaType;
import org.springframework.mock.web.MockMultipartFile;
import org.springframework.security.oauth2.jwt.Jwt;
import org.springframework.security.oauth2.jwt.JwtDecoder;
import org.springframework.test.context.DynamicPropertyRegistry;
import org.springframework.test.context.DynamicPropertySource;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.ResultActions;

@SpringBootTest
@AutoConfigureMockMvc
class GatewayTests {

    private static final String PASSWORD = "test-only-password";
    private static HttpServer rag;
    private static volatile int ragStatus;
    private static volatile String forwardedToken;
    private static volatile String forwardedBody;

    @Autowired MockMvc mvc;
    @Autowired JwtDecoder decoder;

    @DynamicPropertySource
    static void startFakeRagService(DynamicPropertyRegistry registry) throws IOException {
        rag = HttpServer.create(new InetSocketAddress(InetAddress.getLoopbackAddress(), 0), 0);
        rag.createContext("/ask", exchange -> {
            forwardedToken = exchange.getRequestHeaders().getFirst("Authorization");
            forwardedBody = new String(
                    exchange.getRequestBody().readAllBytes(), StandardCharsets.UTF_8);
            byte[] body = """
                    {"answer":"24 days","refused":false,"agent":"company",
                     "sources":["company/leave-policy.md"],"answered_by":"quote"}"""
                    .getBytes(StandardCharsets.UTF_8);
            exchange.getResponseHeaders().add("Content-Type", "application/json");
            exchange.sendResponseHeaders(ragStatus, body.length);
            exchange.getResponseBody().write(body);
            exchange.close();
        });
        rag.createContext("/documents", exchange -> {
            forwardedToken = exchange.getRequestHeaders().getFirst("Authorization");
            forwardedBody = new String(
                    exchange.getRequestBody().readAllBytes(), StandardCharsets.UTF_8);
            byte[] body = (ragStatus == 201
                    ? "{\"title\":\"Gifts\",\"source\":\"uploads/gifts.md\",\"roles\":[\"hr\"],"
                            + "\"chunks\":1,\"replaced\":false,\"pictures\":2,\"unread_pictures\":1}"
                    : "{\"detail\":\"Only HR can add documents.\"}").getBytes(StandardCharsets.UTF_8);
            exchange.getResponseHeaders().add("Content-Type", "application/json");
            exchange.sendResponseHeaders(ragStatus, body.length);
            exchange.getResponseBody().write(body);
            exchange.close();
        });
        rag.start();
        registry.add("gateway.rag-url", () -> "http://127.0.0.1:" + rag.getAddress().getPort());
        registry.add("gateway.jwt-secret", () -> "test-secret-that-is-at-least-32-characters");
        registry.add("gateway.demo-password", () -> PASSWORD);
    }

    @AfterAll
    static void stopFakeRagService() {
        rag.stop(0);
    }

    @BeforeEach
    void reset() {
        ragStatus = 200;
        forwardedToken = null;
        forwardedBody = null;
    }

    private ResultActions login(String username, String password) throws Exception {
        return mvc.perform(post("/api/login").contentType(MediaType.APPLICATION_JSON)
                .content("{\"username\":\"%s\",\"password\":\"%s\"}".formatted(username, password)));
    }

    private String tokenFor(String username) throws Exception {
        String body = login(username, PASSWORD).andExpect(status().isOk())
                .andReturn().getResponse().getContentAsString();
        return JsonPath.read(body, "$.token");
    }

    private ResultActions ask(String token, String body) throws Exception {
        return mvc.perform(post("/api/ask").contentType(MediaType.APPLICATION_JSON)
                .header("Authorization", "Bearer " + token).content(body));
    }

    @Test
    void tokenCarriesTheRoleFromTheUserStore() throws Exception {
        Jwt jwt = decoder.decode(tokenFor("finance"));
        assertThat(jwt.getClaimAsString("role")).isEqualTo("finance");
        assertThat(jwt.getAudience()).containsExactly("rag-service");
        assertThat(jwt.getExpiresAt()).isAfter(jwt.getIssuedAt());
    }

    @Test
    void wrongPasswordAndUnknownUserLookTheSame() throws Exception {
        login("hr", "wrong").andExpect(status().isUnauthorized());
        login("nobody", PASSWORD).andExpect(status().isUnauthorized());
    }

    @Test
    void askNeedsAValidToken() throws Exception {
        mvc.perform(post("/api/ask").contentType(MediaType.APPLICATION_JSON)
                .content("{\"question\":\"How much leave?\"}")).andExpect(status().isUnauthorized());
        ask("not-a-token", "{\"question\":\"How much leave?\"}").andExpect(status().isUnauthorized());
        assertThat(forwardedBody).isNull();
    }

    @Test
    void askForwardsTheTokenAndOnlyTheQuestion() throws Exception {
        String token = tokenFor("employee");
        ask(token, "{\"question\":\"How much leave?\",\"role\":\"hr\"}")
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.sources[0]").value("company/leave-policy.md"));
        assertThat(forwardedToken).isEqualTo("Bearer " + token);
        assertThat(forwardedBody).isEqualTo("{\"question\":\"How much leave?\"}");
    }

    @Test
    void badQuestionIsRejectedBeforeTheRagService() throws Exception {
        ask(tokenFor("employee"), "{\"question\":\" \"}").andExpect(status().isBadRequest());
        assertThat(forwardedBody).isNull();
    }

    @Test
    void ragFailureBecomesServiceUnavailable() throws Exception {
        ragStatus = 500;
        ask(tokenFor("employee"), "{\"question\":\"How much leave?\"}")
                .andExpect(status().isServiceUnavailable());
    }

    private ResultActions upload(String token) throws Exception {
        return mvc.perform(multipart("/api/documents")
                .file(new MockMultipartFile("file", "../secret-name.md", "text/markdown",
                        "Gift text".getBytes(StandardCharsets.UTF_8)))
                .param("title", "Gifts").param("roles", "hr", "finance")
                .header("Authorization", "Bearer " + token));
    }

    @Test
    void uploadForwardsTheFileRolesAndToken() throws Exception {
        ragStatus = 201;
        String token = tokenFor("hr");
        upload(token).andExpect(status().isCreated())
                .andExpect(jsonPath("$.source").value("uploads/gifts.md"))
                .andExpect(jsonPath("$.pictures").value(2))
                .andExpect(jsonPath("$.unread_pictures").value(1));
        assertThat(forwardedToken).isEqualTo("Bearer " + token);
        assertThat(forwardedBody).contains("Gift text", "Gifts", "hr", "finance")
                .doesNotContain("secret-name");
    }

    @Test
    void uploadRefusalReachesTheUser() throws Exception {
        ragStatus = 403;
        upload(tokenFor("employee")).andExpect(status().isForbidden())
                .andExpect(jsonPath("$.detail").value("Only HR can add documents."));
    }

    @Test
    void uploadNeedsAValidToken() throws Exception {
        upload("not-a-token").andExpect(status().isUnauthorized());
        assertThat(forwardedBody).isNull();
    }

    @Test
    void demoPageIsPublic() throws Exception {
        mvc.perform(get("/index.html")).andExpect(status().isOk());
    }
}
