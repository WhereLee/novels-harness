package com.btxt.foundation.contract;

import static com.tngtech.archunit.lang.syntax.ArchRuleDefinition.noClasses;

import com.tngtech.archunit.junit.AnalyzeClasses;
import com.tngtech.archunit.junit.ArchTest;
import com.tngtech.archunit.lang.ArchRule;

@AnalyzeClasses(packages = "com.btxt.foundation")
class ModuleBoundaryTest {

    private static final String[] DOMAINS = {
            "com.btxt.foundation.account..",
            "com.btxt.foundation.catalog..",
            "com.btxt.foundation.wallet..",
            "com.btxt.foundation.order..",
            "com.btxt.foundation.payment..",
            "com.btxt.foundation.flashsale..",
            "com.btxt.foundation.quota.."
    };

    @ArchTest
    static final ArchRule common_does_not_depend_on_domains =
            noClasses().that().resideInAPackage("com.btxt.foundation.common..")
                    .should().dependOnClassesThat().resideInAnyPackage(DOMAINS)
                    .allowEmptyShould(false);

    @ArchTest
    static final ArchRule account_is_a_leaf =
            noClasses().that().resideInAPackage("com.btxt.foundation.account..")
                    .should().dependOnClassesThat().resideInAnyPackage(
                            "com.btxt.foundation.catalog..",
                            "com.btxt.foundation.wallet..",
                            "com.btxt.foundation.order..",
                            "com.btxt.foundation.payment..",
                            "com.btxt.foundation.flashsale..",
                            "com.btxt.foundation.quota..")
                    .allowEmptyShould(false);

    @ArchTest
    static final ArchRule wallet_does_not_depend_upwards =
            noClasses().that().resideInAPackage("com.btxt.foundation.wallet..")
                    .should().dependOnClassesThat().resideInAnyPackage(
                            "com.btxt.foundation.catalog..",
                            "com.btxt.foundation.order..",
                            "com.btxt.foundation.payment..",
                            "com.btxt.foundation.flashsale..",
                            "com.btxt.foundation.quota..")
                    .allowEmptyShould(false);

    @ArchTest
    static final ArchRule catalog_does_not_depend_upwards =
            noClasses().that().resideInAPackage("com.btxt.foundation.catalog..")
                    .should().dependOnClassesThat().resideInAnyPackage(
                            "com.btxt.foundation.wallet..",
                            "com.btxt.foundation.order..",
                            "com.btxt.foundation.payment..",
                            "com.btxt.foundation.flashsale..",
                            "com.btxt.foundation.quota..")
                    .allowEmptyShould(false);
}
