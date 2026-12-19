package dev.rolerag.gateway;

import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Size;
import org.springframework.boot.context.properties.ConfigurationProperties;
import org.springframework.validation.annotation.Validated;

@Validated
@ConfigurationProperties("gateway")
public record GatewayProperties(
        @NotBlank @Size(min = 32) String jwtSecret,
        @NotBlank @Size(min = 12) String demoPassword,
        @NotBlank String ragUrl) {

    /** Keeps the secrets out of logs. */
    @Override
    public String toString() {
        return "GatewayProperties[ragUrl=" + ragUrl + "]";
    }
}
