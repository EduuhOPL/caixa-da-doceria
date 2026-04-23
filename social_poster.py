import requests
import tweepy
from utils import logger, IG_ACCESS_TOKEN, IG_BUSINESS_ID, TWITTER_BEARER_TOKEN

# Twitter setup
client = tweepy.Client(bearer_token=TWITTER_BEARER_TOKEN)

def post_instagram(post):
    try:
        url = f'https://graph.facebook.com/v19.0/{IG_BUSINESS_ID}/media'
        payload = {
            'image_url': post['image_url'],
            'caption': post['caption'],
            'access_token': IG_ACCESS_TOKEN
        }
        response = requests.post(url, data=payload)
        if response.status_code == 200:
            post_id = response.json()['id']
            # Publish
            publish_url = f'https://graph.facebook.com/v19.0/{IG_BUSINESS_ID}/media_publish'
            pub_payload = {'creation_id': post_id, 'access_token': IG_ACCESS_TOKEN}
            pub_resp = requests.post(publish_url, data=pub_payload)
            if pub_resp.status_code == 200:
                logger.info('Posted to IG')
                return pub_resp.json()['id']
        logger.error('IG post failed')
        return None
    except Exception as e:
        logger.error(f'IG error: {e}')
        return None

def post_twitter(post):
    try:
        response = client.create_tweet(text=post['caption'])
        logger.info('Posted to Twitter')
        return response.data['id']
    except Exception as e:
        logger.error(f'Twitter error: {e}')
        return None
