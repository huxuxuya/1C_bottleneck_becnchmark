# SonarQube Community Build with:
# - sonarqube-community-branch-plugin (branch analysis & PR decoration)
# - sonar-bsl-plugin-community (1C:Enterprise / BSL language support)
ARG SONARQUBE_TAG=25.12.0.117093-community
FROM mc1arke/sonarqube-with-community-branch-plugin:${SONARQUBE_TAG}

ARG BSL_PLUGIN_VERSION=1.20.0
ARG BSL_PLUGIN_URL=https://github.com/1c-syntax/sonar-bsl-plugin-community/releases/download/v${BSL_PLUGIN_VERSION}/sonar-communitybsl-plugin-${BSL_PLUGIN_VERSION}.jar

USER root
RUN curl -fsSL "${BSL_PLUGIN_URL}" \
      -o "/opt/sonarqube/extensions/plugins/sonar-communitybsl-plugin-${BSL_PLUGIN_VERSION}.jar" \
 && chown sonarqube:0 "/opt/sonarqube/extensions/plugins/sonar-communitybsl-plugin-${BSL_PLUGIN_VERSION}.jar" \
 && chmod 644 "/opt/sonarqube/extensions/plugins/sonar-communitybsl-plugin-${BSL_PLUGIN_VERSION}.jar"
USER sonarqube
