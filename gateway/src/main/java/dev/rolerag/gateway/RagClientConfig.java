package dev.rolerag.gateway;

import java.net.http.HttpClient;
import java.time.Duration;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.http.client.JdkClientHttpRequestFactory;
import org.springframework.web.client.RestClient;

@Configuration
class RagClientConfig {

    @Bean
    RestClient ragClient(RestClient.Builder builder, GatewayProperties properties) {
        // HTTP/1.1, because the Python server doesn't support the HTTP/2 upgrade Java tries first.
        HttpClient http = HttpClient.newBuilder()
                .version(HttpClient.Version.HTTP_1_1)
                .connectTimeout(Duration.ofSeconds(3))
                .build();
        JdkClientHttpRequestFactory factory = new JdkClientHttpRequestFactory(http);
        // A file with many scanned pages takes the longest.
        factory.setReadTimeout(Duration.ofMinutes(2));
        return builder.baseUrl(properties.ragUrl()).requestFactory(factory).build();
    }
}
