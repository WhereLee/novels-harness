package com.btxt.foundation.quota.persistence;

import com.btxt.foundation.quota.domain.PricingRule;
import org.apache.ibatis.annotations.Mapper;
import org.apache.ibatis.annotations.Select;

@Mapper
public interface PricingMapper {

    @Select("""
            SELECT id, provider, model, input_credits_per_k AS inputCreditsPerK,
                   output_credits_per_k AS outputCreditsPerK,
                   reasoning_credits_per_k AS reasoningCreditsPerK,
                   cached_credits_per_k AS cachedCreditsPerK
            FROM qt_pricing_rules
            WHERE active = TRUE
            ORDER BY effective_from DESC, id DESC
            LIMIT 1
            """)
    PricingRule findDefault();
}
