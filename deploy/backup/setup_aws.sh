#!/usr/bin/env bash
# One-time AWS setup for off-machine backups (deploy/backup/README.md).
# Run with an admin AWS sign-in. Safe to rerun: it reuses what exists.
#
#   bucket   private, encrypted at rest, versioned, HTTPS only; daily/ kept
#            35 days, weekly/ 100, monthly/ 400; overwritten or deleted
#            versions kept 30 days more
#   secret   a random passphrase in SSM (SecureString) and in
#            ~/.config/radshift/backup-passphrase (0600): backups are
#            encrypted with it before they leave this machine, and a lost
#            laptop doesn't lose the key
#   user     radshift-backup: may upload and read backups, never delete
#            them or change the bucket; its key goes in the AWS profile
#            "radshift-backup" on this machine
set -euo pipefail
REGION=${REGION:-us-east-2}
CONF=$HOME/.config/radshift
mkdir -p "$CONF"; chmod 700 "$CONF"
export AWS_REGION=$REGION

BUCKET=$(cat "$CONF/backup-bucket" 2>/dev/null || echo "radshift-backups-$(od -An -N4 -tx4 /dev/urandom | tr -d ' ')")
if ! aws s3api head-bucket --bucket "$BUCKET" 2>/dev/null; then
  aws s3api create-bucket --bucket "$BUCKET" --create-bucket-configuration LocationConstraint="$REGION" \
    --object-ownership BucketOwnerEnforced >/dev/null
fi
echo "$BUCKET" > "$CONF/backup-bucket"
aws s3api put-public-access-block --bucket "$BUCKET" --public-access-block-configuration \
  BlockPublicAcls=true,IgnorePublicAcls=true,BlockPublicPolicy=true,RestrictPublicBuckets=true
aws s3api put-bucket-encryption --bucket "$BUCKET" --server-side-encryption-configuration \
  '{"Rules":[{"ApplyServerSideEncryptionByDefault":{"SSEAlgorithm":"AES256"}}]}'
aws s3api put-bucket-versioning --bucket "$BUCKET" --versioning-configuration Status=Enabled
aws s3api put-bucket-lifecycle-configuration --bucket "$BUCKET" --lifecycle-configuration "$(cat <<J
{"Rules":[
 {"ID":"daily","Filter":{"Prefix":"daily/"},"Status":"Enabled","Expiration":{"Days":35},"NoncurrentVersionExpiration":{"NoncurrentDays":30}},
 {"ID":"weekly","Filter":{"Prefix":"weekly/"},"Status":"Enabled","Expiration":{"Days":100},"NoncurrentVersionExpiration":{"NoncurrentDays":30}},
 {"ID":"monthly","Filter":{"Prefix":"monthly/"},"Status":"Enabled","Expiration":{"Days":400},"NoncurrentVersionExpiration":{"NoncurrentDays":30}},
 {"ID":"tidy","Filter":{"Prefix":""},"Status":"Enabled","AbortIncompleteMultipartUpload":{"DaysAfterInitiation":2},"Expiration":{"ExpiredObjectDeleteMarker":true}}
]}
J
)"
aws s3api put-bucket-policy --bucket "$BUCKET" --policy "$(cat <<J
{"Version":"2012-10-17","Statement":[{"Sid":"HttpsOnly","Effect":"Deny","Principal":"*","Action":"s3:*",
 "Resource":["arn:aws:s3:::$BUCKET","arn:aws:s3:::$BUCKET/*"],"Condition":{"Bool":{"aws:SecureTransport":"false"}}}]}
J
)"

if [ ! -s "$CONF/backup-passphrase" ]; then
  if aws ssm get-parameter --name /radshift/backup/passphrase --with-decryption >/dev/null 2>&1; then
    (umask 077; aws ssm get-parameter --name /radshift/backup/passphrase --with-decryption \
      --query Parameter.Value --output text > "$CONF/backup-passphrase")
  else
    (umask 077; head -c 48 /dev/urandom | base64 -w0 > "$CONF/backup-passphrase")
    aws ssm put-parameter --name /radshift/backup/passphrase --type SecureString \
      --description "Decrypts RadShift database backups in s3://$BUCKET" \
      --value "file://$CONF/backup-passphrase" >/dev/null
  fi
fi
chmod 600 "$CONF/backup-passphrase"

aws iam get-user --user-name radshift-backup >/dev/null 2>&1 || aws iam create-user --user-name radshift-backup >/dev/null
aws iam put-user-policy --user-name radshift-backup --policy-name upload-and-read-backups --policy-document "$(cat <<J
{"Version":"2012-10-17","Statement":[
 {"Effect":"Allow","Action":["s3:PutObject","s3:GetObject"],"Resource":"arn:aws:s3:::$BUCKET/*"},
 {"Effect":"Allow","Action":"s3:ListBucket","Resource":"arn:aws:s3:::$BUCKET"}]}
J
)"
if ! aws configure get aws_access_key_id --profile radshift-backup >/dev/null 2>&1; then
  key=$(aws iam create-access-key --user-name radshift-backup --query 'AccessKey.[AccessKeyId,SecretAccessKey]' --output text)
  aws configure set aws_access_key_id "$(cut -f1 <<<"$key")" --profile radshift-backup
  aws configure set aws_secret_access_key "$(cut -f2 <<<"$key")" --profile radshift-backup
  aws configure set region "$REGION" --profile radshift-backup
fi
echo "bucket $BUCKET ready; uploader profile radshift-backup; passphrase in SSM /radshift/backup/passphrase"
