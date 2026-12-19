package dev.rolerag.gateway;

import jakarta.validation.Valid;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Size;
import java.util.List;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.http.HttpStatus;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.security.oauth2.jwt.Jwt;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.client.RestClient;
import org.springframework.web.client.RestClientException;
import org.springframework.web.server.ResponseStatusException;

@RestController
class AskController {

    private static final Logger log = LoggerFactory.getLogger(AskController.class);

    private final RestClient rag;

    AskController(RestClient ragClient) {
        this.rag = ragClient;
    }

    record Question(@NotBlank @Size(min = 3, max = 500) String question) {}

    record Answer(
            String answer, boolean refused, String agent, List<String> sources, String answered_by) {}

    @PostMapping("/api/ask")
    Answer ask(@Valid @RequestBody Question question, @AuthenticationPrincipal Jwt token) {
        try {
            return rag.post()
                    .uri("/ask")
                    .headers(h -> h.setBearerAuth(token.getTokenValue()))
                    .body(question)
                    .retrieve()
                    .body(Answer.class);
        } catch (RestClientException e) {
            log.error("RAG service call failed: {}", e.getClass().getSimpleName());
            throw new ResponseStatusException(HttpStatus.SERVICE_UNAVAILABLE);
        }
    }
}
