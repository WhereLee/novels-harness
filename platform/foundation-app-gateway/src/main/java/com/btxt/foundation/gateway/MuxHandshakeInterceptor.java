package com.btxt.foundation.gateway;

import java.util.Map;
import org.springframework.http.HttpStatus;
import org.springframework.http.server.ServerHttpRequest;
import org.springframework.http.server.ServerHttpResponse;
import org.springframework.stereotype.Component;
import org.springframework.web.socket.WebSocketHandler;
import org.springframework.web.socket.server.HandshakeInterceptor;

/** 校验一次性 ticket；query 必须恰好为 ticket=<value>，其余参数不接受。 */
@Component
public class MuxHandshakeInterceptor implements HandshakeInterceptor {

    static final String ATTR_USER_ID = "btxt.userId";
    static final String ATTR_SESSION_ID = "btxt.sessionId";

    private final WsTicketService tickets;

    public MuxHandshakeInterceptor(WsTicketService tickets) {
        this.tickets = tickets;
    }

    @Override
    public boolean beforeHandshake(ServerHttpRequest request, ServerHttpResponse response,
                                   WebSocketHandler handler, Map<String, Object> attributes) {
        String query = request.getURI().getRawQuery();
        if (query == null || !query.startsWith("ticket=") || query.indexOf('&') >= 0) {
            response.setStatusCode(HttpStatus.UNAUTHORIZED);
            return false;
        }
        WsTicketService.Ticket ticket = tickets.consume(query.substring("ticket=".length()));
        if (ticket == null) {
            response.setStatusCode(HttpStatus.UNAUTHORIZED);
            return false;
        }
        attributes.put(ATTR_USER_ID, ticket.userId());
        attributes.put(ATTR_SESSION_ID, ticket.sessionId());
        return true;
    }

    @Override
    public void afterHandshake(ServerHttpRequest request, ServerHttpResponse response,
                               WebSocketHandler handler, Exception exception) {
    }
}
