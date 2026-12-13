package com.btxt.foundation.core;

import org.springframework.boot.SpringApplication;
import org.springframework.boot.autoconfigure.SpringBootApplication;
import org.springframework.scheduling.annotation.EnableScheduling;

@SpringBootApplication(scanBasePackages = "com.btxt.foundation")
@EnableScheduling
public class CommerceCoreApplication {

    public static void main(String[] args) {
        SpringApplication.run(CommerceCoreApplication.class, args);
    }
}
