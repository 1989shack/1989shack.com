read -s -p "GitLab access token: " GITLAB_ACCESS_TOKEN
echo
export GITLAB_ACCESS_TOKEN
export TF_STATE_NAME=default

terraform init \
  -backend-config="address=https://gitlab.com/api/v4/projects/38252141/terraform/state/$TF_STATE_NAME" \
  -backend-config="lock_address=https://gitlab.com/api/v4/projects/38252141/terraform/state/$TF_STATE_NAME/lock" \
  -backend-config="unlock_address=https://gitlab.com/api/v4/projects/38252141/terraform/state/$TF_STATE_NAME/lock" \
  -backend-config="username=shacktimemonco" \
  -backend-config="password=$GITLAB_ACCESS_TOKEN" \
  -backend-config="lock_method=POST" \
  -backend-config="unlock_method=DELETE" \
  -backend-config="retry_wait_min=5"

unset GITLAB_ACCESS_TOKEN