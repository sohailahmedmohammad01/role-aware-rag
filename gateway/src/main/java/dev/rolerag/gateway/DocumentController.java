package dev.rolerag.gateway;

import java.io.IOException;
import java.util.List;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.core.io.ByteArrayResource;
import org.springframework.http.HttpStatus;
import org.springframework.http.MediaType;
import org.springframework.http.ResponseEntity;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.security.oauth2.jwt.Jwt;
import org.springframework.util.LinkedMultiValueMap;
import org.springframework.util.MultiValueMap;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.client.HttpClientErrorException;
import org.springframework.web.client.RestClient;
import org.springframework.web.client.RestClientException;
import org.springframework.web.multipart.MultipartFile;
import org.springframework.web.server.ResponseStatusException;

@RestController
class DocumentController {

    private static final Logger log = LoggerFactory.getLogger(DocumentController.class);

    private final RestClient rag;

    DocumentController(RestClient ragClient) {
        this.rag = ragClient;
    }

    record Added(
            String title,
            String source,
            List<String> roles,
            int chunks,
            boolean replaced,
            int pictures,
            int unread_pictures) {}

    record Problem(String detail) {}

    /** Passes the file on. The RAG service decides who may upload, so the rule is in one place. */
    @PostMapping("/api/documents")
    ResponseEntity<?> add(
            @RequestParam String title,
            @RequestParam List<String> roles,
            @RequestParam MultipartFile file,
            @AuthenticationPrincipal Jwt token) throws IOException {
        MultiValueMap<String, Object> form = new LinkedMultiValueMap<>();
        form.add("title", title);
        roles.forEach(role -> form.add("roles", role));
        form.add("file", new ByteArrayResource(file.getBytes()) {
            /** A fixed name, because the original one is never used. */
            @Override
            public String getFilename() {
                return "upload";
            }
        });
        try {
            Added added = rag.post()
                    .uri("/documents")
                    .headers(h -> h.setBearerAuth(token.getTokenValue()))
                    .contentType(MediaType.MULTIPART_FORM_DATA)
                    .body(form)
                    .retrieve()
                    .body(Added.class);
            return ResponseEntity.status(HttpStatus.CREATED).body(added);
        } catch (HttpClientErrorException.Forbidden | HttpClientErrorException.UnprocessableContent e) {
            // These messages are written for the person uploading.
            return ResponseEntity.status(e.getStatusCode()).body(e.getResponseBodyAs(Problem.class));
        } catch (RestClientException e) {
            log.error("RAG service upload failed: {}", e.getClass().getSimpleName());
            throw new ResponseStatusException(HttpStatus.SERVICE_UNAVAILABLE);
        }
    }
}
