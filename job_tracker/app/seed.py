from datetime import timedelta
from .extensions import db
from .models import Job
from .timeutil import today as _today

# Sample listings with made-up companies, so the project works offline.
# To show real jobs, replace this with a call to a jobs API (for example Adzuna).
JOBS = [
    ("Python Developer Intern", "Northwind Labs", "Bengaluru", "Internship", "₹15,000 - ₹25,000 a month", "Python, Flask, SQL", 1),
    ("Backend Developer", "Kaveri Tech", "Bengaluru", "Full-time", "₹5 - ₹8 LPA", "Python, Django, PostgreSQL", 2),
    ("Full Stack Developer Intern", "Coastal Systems", "Mangaluru", "Internship", "₹10,000 - ₹18,000 a month", "JavaScript, Node.js, MySQL", 1),
    ("Data Analyst Intern", "Orchid Analytics", "Hyderabad", "Internship", "₹12,000 - ₹20,000 a month", "SQL, Excel, Power BI", 3),
    ("Software Engineer Trainee", "Brightline Software", "Pune", "Full-time", "₹4 - ₹6 LPA", "Java, Spring Boot, SQL", 4),
    ("QA Automation Engineer", "Meridian Cloud", "Chennai", "Full-time", "₹4.5 - ₹7 LPA", "Selenium, Python, Pytest", 5),
    ("DevOps Intern", "Ironwood Security", "Remote", "Internship", "₹15,000 - ₹22,000 a month", "Docker, Linux, GitHub Actions", 2),
    ("Frontend Developer", "Pixelforge Studio", "Bengaluru", "Full-time", "₹5 - ₹9 LPA", "React, JavaScript, CSS", 6),
    ("Flask Developer", "Tulu Digital", "Mangaluru", "Full-time", "₹3.5 - ₹6 LPA", "Python, Flask, REST APIs", 3),
    ("SQL Developer Intern", "Lotus Fintech", "Mumbai", "Internship", "₹10,000 - ₹16,000 a month", "SQL, MySQL, Reporting", 7),
    ("Business Analyst Intern", "GreenLeaf Data", "Remote", "Internship", "₹8,000 - ₹15,000 a month", "Excel, SQL, Communication", 4),
    ("Python Developer", "Zephyr Apps", "Hyderabad", "Full-time", "₹6 - ₹10 LPA", "Python, FastAPI, AWS", 8),
    ("Web Developer Intern", "Malnad Softworks", "Mysuru", "Internship", "₹8,000 - ₹14,000 a month", "HTML, CSS, JavaScript", 2),
    ("Cloud Support Associate", "Vega Networks", "Pune", "Full-time", "₹4 - ₹6.5 LPA", "AWS, Linux, Networking", 9),
    ("Python Automation Intern", "Aarav Health Tech", "Bengaluru", "Internship", "₹12,000 - ₹20,000 a month", "Python, Scripting, APIs", 5),
    ("Data Engineer Trainee", "Sapphire Retail Tech", "Chennai", "Full-time", "₹5 - ₹8 LPA", "Python, SQL, ETL", 10),
]


def seed_jobs():
    """Insert the sample jobs once. Returns how many were added."""
    if Job.query.count():
        return 0
    today = _today()
    for title, company, location, jtype, salary, tags, days in JOBS:
        description = (
            f"{company} is hiring a {title} for its {location} team. "
            f"You will work with {tags} and ship real features alongside senior engineers. "
            "Final-year students and freshers are welcome to apply."
        )
        db.session.add(Job(title=title, company=company, location=location, job_type=jtype,
                           salary=salary, tags=tags, description=description,
                           posted_date=today - timedelta(days=days)))
    db.session.commit()
    return len(JOBS)
