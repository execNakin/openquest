use std::env;

const NVIDIA_BASE_URL: &str = "https://integrate.api.nvidia.com/v1";
const NVIDIA_MODEL: &str = "nvidia/nemotron-3-ultra-550b-a55b";

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Settings {
    pub base_url: Option<String>,
    pub model: Option<String>,
    pub api: String,
    pub api_key: Option<String>,
}

fn nonempty(name: &str) -> Option<String> {
    env::var(name).ok().filter(|value| !value.trim().is_empty())
}

pub fn settings() -> Settings {
    resolve(
        nonempty("GENESIS_LLM_BASE_URL"),
        nonempty("GENESIS_LLM_MODEL"),
        nonempty("GENESIS_LLM_API"),
        nonempty("NVIDIA_API_KEY").or_else(|| nonempty("GENESIS_LLM_API_KEY")),
    )
}

fn resolve(
    configured_base: Option<String>,
    configured_model: Option<String>,
    configured_api: Option<String>,
    api_key: Option<String>,
) -> Settings {
    let key_only_nvidia =
        configured_base.is_none() && configured_model.is_none() && api_key.is_some();
    let base_url = configured_base.or_else(|| key_only_nvidia.then(|| NVIDIA_BASE_URL.into()));
    let model = configured_model.or_else(|| key_only_nvidia.then(|| NVIDIA_MODEL.into()));
    let api = configured_api.unwrap_or_else(|| "chat_completions".into());
    Settings {
        base_url,
        model,
        api,
        api_key,
    }
}

impl Settings {
    pub fn configured(&self) -> bool {
        let (Some(base_url), Some(model)) = (&self.base_url, &self.model) else {
            return false;
        };
        (base_url.trim_end_matches('/') != NVIDIA_BASE_URL || model != NVIDIA_MODEL)
            || self.api_key.is_some()
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn one_nvidia_key_resolves_complete_default_configuration() {
        let settings = resolve(None, None, None, Some("test-only-secret".into()));
        assert_eq!(settings.base_url.as_deref(), Some(NVIDIA_BASE_URL));
        assert_eq!(settings.model.as_deref(), Some(NVIDIA_MODEL));
        assert_eq!(settings.api, "chat_completions");
        assert!(settings.configured());
    }

    #[test]
    fn nvidia_model_requires_a_server_side_key() {
        let settings = resolve(
            Some(NVIDIA_BASE_URL.into()),
            Some(NVIDIA_MODEL.into()),
            None,
            None,
        );
        assert!(!settings.configured());
    }

    #[test]
    fn custom_local_provider_can_run_without_a_key() {
        let settings = resolve(
            Some("http://127.0.0.1:8000/v1".into()),
            Some("local-model".into()),
            Some("responses".into()),
            None,
        );
        assert!(settings.configured());
    }
}
